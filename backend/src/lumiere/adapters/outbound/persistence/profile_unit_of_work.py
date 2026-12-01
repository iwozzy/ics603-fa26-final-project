from typing import Self, override

from sqlalchemy import text

from lumiere.adapters.outbound.persistence.following_repository import (
    PostgresFollowingRepository,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresUnitOfWork
from lumiere.adapters.outbound.persistence.watchlist_repository import (
    PostgresWatchlistRepository,
)
from lumiere.application.ports.following import FollowingRepository
from lumiere.application.ports.watchlist import WatchlistRepository


class PostgresProfileUnitOfWork(PostgresUnitOfWork):
    """Reads following and watchlist from one consistent snapshot."""

    follows: FollowingRepository
    watchlist: WatchlistRepository

    @override
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        await self.session.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        self.follows = PostgresFollowingRepository(self.session)
        self.watchlist = PostgresWatchlistRepository(self.session)
        return self
