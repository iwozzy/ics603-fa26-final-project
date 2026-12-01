from lumiere.application.ports.watchlist import WatchlistUnitOfWorkFactory
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import WatchlistFailed
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.watchlist import MovieIdentity, WatchlistSnapshot

GUEST_WATCHLIST_LIMIT = 10


class SaveMovie:
    def __init__(self, factory: WatchlistUnitOfWorkFactory) -> None:
        self.factory = factory

    async def execute(self, identity: MovieIdentity, seen: bool, context: GuestContext) -> WatchlistSnapshot:
        if (identity.provider != CatalogProvider.TMDB
                or type(identity.provider_id) is not int
                or not 1 <= identity.provider_id <= MAX_PROVIDER_ID
                or type(seen) is not bool):
            raise WatchlistFailed('invalid_identity')
        async with self.factory() as uow:
            if not await uow.watchlist.lock_profile(context.profile_id):
                raise WatchlistFailed('session')
            if not await uow.watchlist.add(context.profile_id, identity, seen):
                raise WatchlistFailed('missing_movie')
            snapshot = WatchlistSnapshot(await uow.watchlist.list_movies(context.profile_id), GUEST_WATCHLIST_LIMIT)
            if len(snapshot.movies) > GUEST_WATCHLIST_LIMIT:
                raise WatchlistFailed('watchlist_limit')
            await uow.commit()
            return snapshot
