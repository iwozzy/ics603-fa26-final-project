from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Protocol, Self

from lumiere.domain.movie_credits import HydratedMovie

REFRESH_AFTER_DAYS = 7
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
class StampOnly:
    """A movie TMDB answered permanently: stamp it so it is not fetched for a week."""

    provider_id: int


type MovieCreditsEntry = HydratedMovie | StampOnly


class MovieCreditsQueue(Protocol):
    def enqueue(self, batch: tuple[MovieCreditsEntry, ...]) -> bool: ...


class MovieCreditsCatalog(Protocol):
    async def fetch(self, provider_id: int) -> HydratedMovie: ...


class MovieCreditsRepository(Protocol):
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
