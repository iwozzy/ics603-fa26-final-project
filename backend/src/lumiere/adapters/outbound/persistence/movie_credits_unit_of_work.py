from typing import Self, override

from lumiere.adapters.outbound.persistence.movie_credits_repository import (
    PostgresMovieCreditsRepository,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.application.ports.movie_credits import MovieCreditsRepository


class PostgresMovieCreditsUnitOfWork(PostgresUnitOfWork):
    movie_credits: MovieCreditsRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.movie_credits = PostgresMovieCreditsRepository(self.session)
        return self
