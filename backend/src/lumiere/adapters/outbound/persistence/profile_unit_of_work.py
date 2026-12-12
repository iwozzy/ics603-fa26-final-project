from typing import Self, override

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
        try:
            # Psycopg folds these into BEGIN, saving a SET TRANSACTION round trip.
            await self.session.connection(
                execution_options={
                    "isolation_level": "REPEATABLE READ",
                    "postgresql_readonly": True,
                }
            )
        except BaseException as error:
            # `async with` skips __aexit__ when __aenter__ raises; apply the
            # base cleanup (rollback/close, invalidate on cancel, storage error).
            await self.__aexit__(type(error), error, error.__traceback__)
            raise
        self.follows = PostgresFollowingRepository(self.session)
        self.watchlist = PostgresWatchlistRepository(self.session)
        return self
