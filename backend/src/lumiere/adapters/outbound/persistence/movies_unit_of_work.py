from typing import Self, override

from lumiere.adapters.outbound.persistence.movies_repository import (
    PostgresMoviesRepository,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.application.ports.movies import MoviesRepository


class PostgresMoviesUnitOfWork(PostgresUnitOfWork):
    movies: MoviesRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.movies = PostgresMoviesRepository(self.session)
        return self
