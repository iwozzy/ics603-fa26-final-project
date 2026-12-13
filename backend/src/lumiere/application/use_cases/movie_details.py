import asyncio
from dataclasses import replace
from datetime import datetime, timedelta

from lumiere.application.ports.clock import Clock
from lumiere.application.ports.movie_credits import (
    PERMANENT_CATEGORIES,
    REFRESH_AFTER_DAYS,
    MovieCreditsCatalog,
    MovieCreditsEntry,
    MovieCreditsQueue,
    StampOnly,
)
from lumiere.application.ports.movie_details import (
    MovieDetailsRead,
    MovieDetailsUnitOfWorkFactory,
    StoredMovie,
)
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import HydrationFailed, MovieDetailsFailed, SearchFailed
from lumiere.domain.movie_details import StoredCredit, merge_credits
from lumiere.domain.timeline import valid_movie_id


class GetMovieDetails:
    """Serve a movie's details; stale credits are fetched from TMDB on the way.

    Every TMDB or quota failure serves the stored credits. A TMDB answer is
    written in the background after the response.
    """

    def __init__(
        self,
        factory: MovieDetailsUnitOfWorkFactory,
        catalog: MovieCreditsCatalog,
        gate: ProviderGate,
        queue: MovieCreditsQueue,
        clock: Clock,
        *,
        provider_timeout: float = 5,
    ) -> None:
        self.factory = factory
        self.catalog = catalog
        self.gate = gate
        self.queue = queue
        self.clock = clock
        self.provider_timeout = provider_timeout

    async def execute(
        self, movie_id: int, include_credits: bool, context: GuestContext
    ) -> MovieDetailsRead:
        if not valid_movie_id(movie_id):
            raise MovieDetailsFailed("invalid_request")
        async with self.factory() as uow:
            stored = await uow.movie_details.read(
                context.profile_id, movie_id, with_credits=include_credits
            )
        # Unknown and not-on-this-timeline are indistinguishable by design.
        if stored is None:
            raise MovieDetailsFailed("not_found")
        if stored.credits is None:
            return MovieDetailsRead(stored.details, "none")
        if not self._stale(stored.credits_hydrated_at):
            served = tuple(s.credit for s in stored.credits)
            return MovieDetailsRead(replace(stored.details, credits=served), "stored")
        return await self._from_provider(stored, stored.credits, context)

    def _stale(self, hydrated_at: datetime | None) -> bool:
        return hydrated_at is None or hydrated_at < self.clock.now() - timedelta(
            days=REFRESH_AFTER_DAYS
        )

    async def _from_provider(
        self,
        stored: StoredMovie,
        stored_credits: tuple[StoredCredit, ...],
        context: GuestContext,
    ) -> MovieDetailsRead:
        def fallback(category: str) -> MovieDetailsRead:
            served = tuple(s.credit for s in stored_credits)
            details = replace(stored.details, credits=served)
            return MovieDetailsRead(details, "fallback", category)

        if self.gate.cooling_down():
            # Waiting out a 429 would outlast the client's deadline.
            return fallback("cooldown")
        try:
            # One attempt, the wait in the gate's line included.
            async with asyncio.timeout(self.provider_timeout):
                fetched = await self.gate.run(
                    context, lambda: self.catalog.fetch(stored.provider_id)
                )
        except ProviderGateClosed:
            # Shutdown refused the start; any other cancellation propagates.
            return fallback("closed")
        except TimeoutError:
            return fallback("deadline")
        except SearchFailed as error:
            return fallback(error.category)
        except HydrationFailed as error:
            if error.category in PERMANENT_CATEGORIES:
                # Not fetched again on every open for a week.
                self._enqueue((StampOnly(stored.provider_id),))
            return fallback(error.category)
        except Exception:  # noqa: BLE001 — any failure serves the stored credits
            return fallback("internal")
        self._enqueue((fetched,))
        credits = merge_credits(stored_credits, fetched)
        return MovieDetailsRead(replace(stored.details, credits=credits), "provider")

    def _enqueue(self, batch: tuple[MovieCreditsEntry, ...]) -> None:
        try:
            self.queue.enqueue(batch)
        except Exception:  # noqa: BLE001, S110 — persistence never gates the response
            pass
