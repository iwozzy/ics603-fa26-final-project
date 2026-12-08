from lumiere.application.ports.profile import ProfileUnitOfWorkFactory
from lumiere.application.use_cases.following import GUEST_FOLLOW_LIMIT
from lumiere.application.use_cases.watchlist import GUEST_WATCHLIST_LIMIT
from lumiere.domain.access import GuestContext
from lumiere.domain.following import FollowingSnapshot
from lumiere.domain.profile import ProfileSnapshot
from lumiere.domain.watchlist import WatchlistSnapshot


class GetProfile:
    def __init__(self, factory: ProfileUnitOfWorkFactory) -> None:
        self.factory = factory

    async def execute(self, context: GuestContext) -> ProfileSnapshot:
        async with self.factory() as uow:
            people = await uow.follows.list_people(context.profile_id)
            movies = await uow.watchlist.list_movies(context.profile_id)
        return ProfileSnapshot(
            FollowingSnapshot(people, GUEST_FOLLOW_LIMIT),
            WatchlistSnapshot(movies, GUEST_WATCHLIST_LIMIT),
        )
