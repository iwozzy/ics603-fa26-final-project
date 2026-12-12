from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from types import TracebackType
from typing import Literal, Protocol, Self

from lumiere.domain.movie_credits import HydratedMovie

MOVIES_PER_BATCH = 10
REFRESH_AFTER_DAYS = 7
STRIKE_LIMIT = 3
# Failures TMDB will answer the same way next time; the movie is stamped for a week.
PERMANENT_CATEGORIES = frozenset(
    {
        "provider_not_found",
        "provider_response",
        "provider_oversize",
        "provider_identity_mismatch",
        "provider_credit_conflict",
    }
)


@dataclass(frozen=True)
class PendingMovie:
    movie_id: int
    provider_id: int


class MovieCreditsCatalog(Protocol):
    async def fetch(self, provider_id: int) -> HydratedMovie: ...


class MovieCreditsRepository(Protocol):
    async def pending(
        self, limit: int, refresh_after_days: int
    ) -> list[PendingMovie]: ...

    async def write(
        self, hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
    ) -> None:
        """Write a batch in one statement; stamp_only holds provider (TMDB) ids."""
        ...


class MovieCreditsUnitOfWork(Protocol):
    movie_credits: MovieCreditsRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


type MovieCreditsUnitOfWorkFactory = Callable[[], MovieCreditsUnitOfWork]


@dataclass
class MovieCreditsPassObservation:
    """Filled in while a run goes; final when the run's observation exits."""

    outcome: Literal["succeeded", "empty", "stopped", "failed", "cancelled"] = "failed"
    batches: int = 0
    hydrated: int = 0
    permanent_failures: int = 0
    temporary_failures: int = 0
    struck_out: int = 0
    people: int = 0
    credits: int = 0
    duration_ms: int = 0
    # Failed write attempts in the run, and the category of the last one:
    # "timeout", a storage category such as "storage", or "internal".
    write_failures: int = 0
    write_failure: str | None = None


type ObserveMovieCreditsPass = Callable[
    [MovieCreditsPassObservation], AbstractContextManager[None]
]
