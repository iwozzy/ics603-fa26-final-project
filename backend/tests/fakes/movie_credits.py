import asyncio
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from datetime import date
from types import TracebackType
from typing import Self

from lumiere.application.movie_credits_worker import MovieCreditsWorker
from lumiere.application.ports.hydration_clock import HydrationClock
from lumiere.application.ports.movie_credits import (
    MovieCreditsPassObservation,
    MovieCreditsRepository,
    PendingMovie,
)
from lumiere.domain.movie_credits import (
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)
from tests.fakes.gate import RecordingGate
from tests.fakes.hydration import ControlledHydrationClock

type WriteError = Callable[[Sequence[HydratedMovie], Sequence[int]], Exception | None]


def hydrated_movie(provider_id: int) -> HydratedMovie:
    """One movie with one cast credit by a person unique to it."""
    person = provider_id * 10
    return HydratedMovie(
        HydratedMovieDetails(
            provider_id,
            f"Movie {provider_id}",
            None,
            None,
            None,
            date(2001, 1, 1),
            None,
            None,
            None,
            None,
        ),
        (CreditPerson(person, f"Person {person}", None),),
        (HydratedCredit(f"credit-{provider_id}", person, "cast", None, None, None, 0),),
    )


def pending_movies(count: int, *, first_id: int = 1) -> list[PendingMovie]:
    """Movie ids 1..count with provider ids offset by 1000, in selection order."""
    return [
        PendingMovie(movie_id, movie_id + 1000)
        for movie_id in range(first_id, first_id + count)
    ]


class MemoryMovieCredits:
    """A movie store and unit-of-work factory; a write takes effect on commit."""

    def __init__(self, movies: Sequence[PendingMovie] = ()) -> None:
        self.movies = list(movies)
        self.fresh: set[int] = set()
        self.selects: list[list[int]] = []
        self.write_attempts: list[tuple[list[int], list[int]]] = []
        self.writes: list[tuple[list[int], list[int]]] = []
        self.read_error: Exception | None = None
        self.write_error: WriteError | None = None
        self.write_started = asyncio.Event()
        self.write_gate = asyncio.Event()
        self.write_gate.set()
        self.write_cancelled = False
        self.write_delay = 0.0  # Real seconds, for timeout tests.

    def __call__(self) -> "MemoryMovieCreditsUnitOfWork":
        return MemoryMovieCreditsUnitOfWork(self)

    def stale(self, provider_id: int) -> None:
        self.fresh.discard(provider_id)

    async def pending(self, limit: int, refresh_after_days: int) -> list[PendingMovie]:
        if self.read_error is not None:
            raise self.read_error
        batch = [m for m in self.movies if m.provider_id not in self.fresh][:limit]
        self.selects.append([movie.provider_id for movie in batch])
        return batch


class MemoryMovieCreditsUnitOfWork:
    def __init__(self, store: MemoryMovieCredits) -> None:
        self.store = store
        self.movie_credits: MovieCreditsRepository = self
        self.staged: tuple[list[int], list[int]] | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.staged = None

    async def pending(self, limit: int, refresh_after_days: int) -> list[PendingMovie]:
        return await self.store.pending(limit, refresh_after_days)

    async def write(
        self, hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
    ) -> None:
        store = self.store
        written = [movie.details.provider_id for movie in hydrated]
        store.write_attempts.append((written, list(stamp_only)))
        store.write_started.set()
        try:
            await store.write_gate.wait()
            if store.write_delay:
                await asyncio.sleep(store.write_delay)
        except asyncio.CancelledError:
            store.write_cancelled = True
            raise
        if store.write_error is not None:
            error = store.write_error(hydrated, stamp_only)
            if error is not None:
                raise error
        self.staged = (written, list(stamp_only))

    async def commit(self) -> None:
        if self.staged is not None:
            written, stamped = self.staged
            self.store.writes.append(self.staged)
            self.store.fresh.update(written, stamped)
            self.staged = None

    async def rollback(self) -> None:
        self.staged = None


class ScriptedMovieCreditsCatalog:
    """Succeeds unless scripted: ``script`` errors are raised once each, in
    order; an ``always`` error is raised on every call."""

    def __init__(self, clock: HydrationClock | None = None) -> None:
        self.clock = clock
        self.script: dict[int, list[BaseException]] = {}
        self.always: dict[int, BaseException] = {}
        self.calls: list[tuple[int, float]] = []
        # A scripted answer per provider id, in place of hydrated_movie(id).
        self.movies: dict[int, HydratedMovie] = {}
        # When set, every fetch waits for it after recording the call.
        self.hold: asyncio.Event | None = None

    async def fetch(self, provider_id: int) -> HydratedMovie:
        self.calls.append(
            (provider_id, self.clock.monotonic() if self.clock is not None else 0.0)
        )
        if self.hold is not None:
            await self.hold.wait()
        if provider_id in self.always:
            raise self.always[provider_id]
        queued = self.script.get(provider_id)
        if queued:
            raise queued.pop(0)
        return self.movies.get(provider_id) or hydrated_movie(provider_id)


def idle_movie_credits_worker(
    observe: Callable[[MovieCreditsPassObservation], AbstractContextManager[None]]
    | None = None,
) -> MovieCreditsWorker:
    """A worker with no stale movies: every run is empty."""
    return MovieCreditsWorker(
        MemoryMovieCredits(),
        ScriptedMovieCreditsCatalog(),
        RecordingGate(),
        ControlledHydrationClock(),
        observe=observe,
    )
