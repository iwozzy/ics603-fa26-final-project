from types import TracebackType
from typing import Self, override

from lumiere.adapters.outbound.persistence.movie_details_repository import (
    PostgresMovieDetailsRepository,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.application.ports.movie_details import MovieDetailsRepository
from lumiere.domain.errors import MovieDetailsFailed, SearchFailed


class PostgresMovieDetailsUnitOfWork(PostgresUnitOfWork):
    movie_details: MovieDetailsRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.movie_details = PostgresMovieDetailsRepository(self.session)
        return self

    @override
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            await super().__aexit__(exc_type, exc, tb)
        except SearchFailed as error:
            raise MovieDetailsFailed(error.category) from None
