from types import TracebackType
from typing import Protocol, Self

from lumiere.domain.movie_search import MovieSearchCandidate


class MoviesRepository(Protocol):
    async def upsert_batch(self, movies: tuple[MovieSearchCandidate, ...]) -> None: ...


class MoviesUnitOfWork(Protocol):
    movies: MoviesRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


class MoviesUnitOfWorkFactory(Protocol):
    def __call__(self) -> MoviesUnitOfWork: ...


class MoviesPersistenceQueue(Protocol):
    def enqueue(self, movies: tuple[MovieSearchCandidate, ...], /) -> bool: ...
