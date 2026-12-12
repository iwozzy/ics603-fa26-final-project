"""Background worker that hydrates stored movies' details and credits."""

import asyncio
from collections.abc import Sequence
from enum import Enum, auto
from time import monotonic
from typing import Literal

from lumiere.application.observation import observed
from lumiere.application.ports.hydration_clock import HydrationClock
from lumiere.application.ports.movie_credits import (
    MOVIES_PER_BATCH,
    PERMANENT_CATEGORIES,
    REFRESH_AFTER_DAYS,
    STRIKE_LIMIT,
    MovieCreditsBatchObservation,
    MovieCreditsCatalog,
    MovieCreditsPassObservation,
    MovieCreditsUnitOfWorkFactory,
    ObserveMovieCreditsBatch,
    ObserveMovieCreditsPass,
    PendingMovie,
)
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.domain.errors import HydrationFailed, SearchFailed
from lumiere.domain.movie_credits import HydratedMovie


class _Failure(Enum):
    PERMANENT = auto()
    TEMPORARY = auto()


def _classify(
    batch: Sequence[PendingMovie], results: Sequence[HydratedMovie | _Failure]
) -> tuple[
    list[tuple[PendingMovie, HydratedMovie]], list[PendingMovie], list[PendingMovie]
]:
    """Split a batch into (successes, permanent failures, temporary failures)."""
    hydrated: list[tuple[PendingMovie, HydratedMovie]] = []
    permanent: list[PendingMovie] = []
    temporary: list[PendingMovie] = []
    for movie, result in zip(batch, results, strict=True):
        if isinstance(result, HydratedMovie):
            hydrated.append((movie, result))
        elif result is _Failure.PERMANENT:
            permanent.append(movie)
        else:
            temporary.append(movie)
    return hydrated, permanent, temporary


def _write_failure(error: Exception) -> str:
    """A category for a failed write; never the error's text."""
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, SearchFailed):
        return error.category
    return "internal"


type _RunEnd = Literal["empty", "succeeded", "stopped"]


def _continues(batch: Sequence[PendingMovie]) -> _RunEnd | None:
    """A full batch may have more behind it; a short one was the last."""
    return None if len(batch) == MOVIES_PER_BATCH else "succeeded"


def _ms_since(started: float) -> int:
    return int((monotonic() - started) * 1000)


def _fold(
    run: MovieCreditsPassObservation, batch: MovieCreditsBatchObservation
) -> None:
    """Add one batch's counts to its run's."""
    run.batches += 1 if batch.movies else 0
    run.hydrated += batch.hydrated
    run.permanent_failures += batch.permanent_failures
    run.temporary_failures += batch.temporary_failures
    run.struck_out += batch.struck_out
    run.people += batch.people
    run.credits += batch.credits
    run.write_failures += batch.write_failures
    run.write_failure = batch.write_failure or run.write_failure


class MovieCreditsWorker:
    """One "run requested" flag drives one loop of batches.

    A request during a run sets the flag again, so exactly one more run
    follows. A run continues while batches are full and every movie in them
    was written or stamped; a temporary failure ends it until the next request.
    A movie that fails temporarily in STRIKE_LIMIT consecutive runs is stamped
    without data, so one bad movie cannot hold a batch slot forever.
    """

    def __init__(
        self,
        factory: MovieCreditsUnitOfWorkFactory,
        catalog: MovieCreditsCatalog,
        gate: ProviderGate,
        clock: HydrationClock,
        *,
        max_attempts: int = 3,
        attempt_timeout: float = 5,
        retry_delay: float = 1,
        transaction_timeout: float = 5,
        write_timeout: float = 30,
        observe: ObserveMovieCreditsPass | None = None,
        observe_batch: ObserveMovieCreditsBatch | None = None,
    ) -> None:
        self.factory = factory
        self._catalog = catalog
        self._gate = gate
        self._clock = clock
        self._max_attempts = max_attempts
        self._attempt_timeout = attempt_timeout
        self._retry_delay = retry_delay
        self._transaction_timeout = transaction_timeout
        # One statement carries a whole batch; the dev database has taken
        # seconds for what runs in milliseconds locally.
        self._write_timeout = write_timeout
        self._observe = observe
        self._observe_batch = observe_batch
        # Consecutive temporary-failure runs per movie id, oldest first.
        self._strikes: dict[int, int] = {}
        self._requested = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._closed = False

    def request(self) -> None:
        if not self._closed:
            self._requested.set()

    def start(self) -> None:
        if self._task is not None or self._closed:
            raise RuntimeError("movie credits worker already started or closed")
        self._task = asyncio.create_task(self._run(), name="movie-credits")

    async def close(self) -> None:
        self._closed = True
        if self._task is not None:
            # Cancelling mid-write discards the connection, which rolls back.
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            await self._requested.wait()
            self._requested.clear()
            await self._pass()

    async def _pass(self) -> None:
        observation = MovieCreditsPassObservation()
        started = monotonic()
        with observed(self._observe, observation):
            try:
                while True:
                    batch = MovieCreditsBatchObservation()
                    try:
                        ended = await self._observed_batch(batch)
                    finally:
                        _fold(observation, batch)
                    if ended is not None:
                        observation.outcome = (
                            "succeeded"
                            if ended == "empty" and observation.batches
                            else ended
                        )
                        break
            except asyncio.CancelledError:
                observation.outcome = "cancelled"
                raise
            except Exception:  # noqa: BLE001 — one failed run cannot stop the loop
                observation.outcome = "failed"
            finally:
                observation.duration_ms = _ms_since(started)

    async def _observed_batch(
        self, batch: MovieCreditsBatchObservation
    ) -> _RunEnd | None:
        # The observation encloses the batch, so its queries and provider
        # calls are traced as its children, and it is sent when it ends.
        started = monotonic()
        with observed(self._observe_batch, batch):
            try:
                return await self._batch(batch)
            except asyncio.CancelledError:
                batch.outcome = "cancelled"
                raise
            except Exception:
                batch.outcome = "failed"
                raise
            finally:
                batch.duration_ms = _ms_since(started)

    async def _batch(self, observation: MovieCreditsBatchObservation) -> _RunEnd | None:
        """Hydrate one batch; return how the run ends, or None to go on."""
        started = monotonic()
        async with asyncio.timeout(self._transaction_timeout):
            async with self.factory() as uow:
                batch = await uow.movie_credits.pending(
                    MOVIES_PER_BATCH, REFRESH_AFTER_DAYS
                )
        observation.select_ms = _ms_since(started)
        if not batch:
            observation.outcome = "empty"
            return "empty"
        observation.outcome = "unwritten"
        observation.movies = len(batch)

        started = monotonic()
        results = await self._fetch_all(batch)
        observation.fetch_ms = _ms_since(started)
        hydrated, permanent, temporary = _classify(batch, results)
        observation.permanent_failures = len(permanent)
        observation.temporary_failures = len(temporary)
        # A strike means "this movie fails while others succeed". With no
        # success in the batch, the provider (token, outage, base URL) is the
        # suspect, so no movie is struck.
        struck = (
            [movie for movie in temporary if self._at_strike_limit(movie)]
            if hydrated
            else []
        )
        temporary = [movie for movie in temporary if movie not in struck]

        if hydrated or permanent or struck:
            payload = [movie for _, movie in hydrated]
            if not await self._write(payload, [*permanent, *struck], observation):
                # The failed write is a temporary failure for every movie in it.
                return await self._after_failed_write(batch, permanent, observation)
            observation.hydrated = len(payload)
            observation.struck_out = len(struck)
            observation.people = len(
                {person.provider_id for movie in payload for person in movie.people}
            )
            observation.credits = len(
                {
                    credit.provider_credit_id
                    for movie in payload
                    for credit in movie.credits
                }
            )
            for movie in (*(pending for pending, _ in hydrated), *permanent, *struck):
                self._strikes.pop(movie.movie_id, None)
        if hydrated:
            for movie in temporary:
                self._strike(movie.movie_id)

        # A full batch with no success ends the run, so a misconfiguration that
        # makes every answer permanent stamps at most one batch per wake-up.
        if temporary or (not hydrated and len(batch) == MOVIES_PER_BATCH):
            return "stopped"
        return _continues(batch)

    async def _after_failed_write(
        self,
        batch: Sequence[PendingMovie],
        permanent: Sequence[PendingMovie],
        observation: MovieCreditsBatchObservation,
    ) -> _RunEnd | None:
        """Stamp, without data, the movies this failure gives a third strike.

        Data the database rejects cannot jam a batch forever: the stamp-only
        write carries no TMDB data, so it cannot be rejected for it.
        """
        struck = [movie for movie in batch if self._at_strike_limit(movie)]
        stamp = [*permanent, *(movie for movie in struck if movie not in permanent)]
        if not struck or not await self._write([], stamp, observation):
            for movie in batch:
                self._strike(movie.movie_id)
            return "stopped"
        observation.struck_out = len(struck)
        for movie in stamp:
            self._strikes.pop(movie.movie_id, None)
        remaining = [movie for movie in batch if movie not in stamp]
        for movie in remaining:
            self._strike(movie.movie_id)
        if remaining:
            return "stopped"
        return _continues(batch)

    def _at_strike_limit(self, movie: PendingMovie) -> bool:
        return self._strikes.get(movie.movie_id, 0) + 1 >= STRIKE_LIMIT

    async def _fetch_all(
        self, batch: Sequence[PendingMovie]
    ) -> list[HydratedMovie | _Failure]:
        tasks = [asyncio.create_task(self._fetch(movie)) for movie in batch]
        try:
            return await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    async def _fetch(self, movie: PendingMovie) -> HydratedMovie | _Failure:
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await self._gate.run(
                    None, lambda: self._fetch_once(movie.provider_id)
                )
            except HydrationFailed as error:
                if error.retryable and attempt < self._max_attempts:
                    await self._clock.sleep(self._retry_delay)
                    continue
                if error.category in PERMANENT_CATEGORIES:
                    return _Failure.PERMANENT
                return _Failure.TEMPORARY
            except Exception:  # noqa: BLE001 — an unknown failure may pass; retry next run
                return _Failure.TEMPORARY
        return _Failure.TEMPORARY

    async def _fetch_once(self, provider_id: int) -> HydratedMovie:
        try:
            async with asyncio.timeout(self._attempt_timeout):
                return await self._catalog.fetch(provider_id)
        except TimeoutError:
            raise HydrationFailed("provider_transport", retryable=True) from None

    async def _write(
        self,
        hydrated: Sequence[HydratedMovie],
        stamp: Sequence[PendingMovie],
        observation: MovieCreditsBatchObservation,
    ) -> bool:
        stamp_only = [movie.provider_id for movie in stamp]
        for attempt in range(1, self._max_attempts + 1):
            started = monotonic()
            try:
                async with asyncio.timeout(self._write_timeout):
                    async with self.factory() as uow:
                        await uow.movie_credits.write(hydrated, stamp_only)
                        await uow.commit()
            except Exception as error:  # noqa: BLE001 — bounded storage retry
                observation.write_ms += _ms_since(started)
                observation.write_failures += 1
                observation.write_failure = _write_failure(error)
                if attempt == self._max_attempts:
                    return False
                await self._clock.sleep(self._retry_delay)
            else:
                observation.write_ms += _ms_since(started)
                observation.outcome = "written"
                return True
        return False

    def _strike(self, movie_id: int) -> None:
        strikes = self._strikes.pop(movie_id, 0) + 1
        if len(self._strikes) >= MOVIES_PER_BATCH * STRIKE_LIMIT:
            del self._strikes[next(iter(self._strikes))]
        self._strikes[movie_id] = strikes
