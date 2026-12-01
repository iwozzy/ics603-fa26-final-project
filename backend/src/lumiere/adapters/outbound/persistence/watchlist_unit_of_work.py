from typing import Self, override

from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.adapters.outbound.persistence.watchlist_repository import (
    PostgresWatchlistRepository,
)
from lumiere.application.ports.watchlist import WatchlistRepository


class PostgresWatchlistUnitOfWork(PostgresUnitOfWork):
    watchlist: WatchlistRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.watchlist = PostgresWatchlistRepository(self.session)
        return self
