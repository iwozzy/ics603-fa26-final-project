from typing import Self, override

from lumiere.adapters.outbound.persistence.overview_embedding_repository import (
    PostgresOverviewEmbeddingRepository,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.application.ports.overview_embeddings import OverviewEmbeddingRepository


class PostgresOverviewEmbeddingUnitOfWork(PostgresUnitOfWork):
    overviews: OverviewEmbeddingRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.overviews = PostgresOverviewEmbeddingRepository(self.session)
        return self
