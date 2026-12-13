from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from lumiere.domain.access import GuestContext
from lumiere.domain.movie_details import MovieDetails, StoredCredit


@dataclass(frozen=True)
class StoredMovie:
    """A visible movie as stored: details.credits is always None; credits holds them."""

    details: MovieDetails
    provider_id: int
    credits_hydrated_at: datetime | None
    # None when credits were not requested.
    credits: tuple[StoredCredit, ...] | None


class GetMovieDetailsPort(Protocol):
    async def execute(
        self, movie_id: int, include_credits: bool, context: GuestContext
    ) -> MovieDetails: ...


class MovieDetailsRepository(Protocol):
    async def read(
        self, profile_id: UUID, movie_id: int, *, with_credits: bool
    ) -> StoredMovie | None: ...


class MovieDetailsUnitOfWork(Protocol):
    movie_details: MovieDetailsRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


class MovieDetailsUnitOfWorkFactory(Protocol):
    def __call__(self) -> MovieDetailsUnitOfWork: ...
