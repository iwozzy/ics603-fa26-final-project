from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from lumiere.domain.access import GuestContext
from lumiere.domain.movie_details import MovieDetails


class GetMovieDetailsPort(Protocol):
    async def execute(
        self, movie_id: int, include_credits: bool, context: GuestContext
    ) -> MovieDetails: ...


class MovieDetailsRepository(Protocol):
    async def read(
        self, profile_id: UUID, movie_id: int, *, with_credits: bool
    ) -> MovieDetails | None: ...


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
