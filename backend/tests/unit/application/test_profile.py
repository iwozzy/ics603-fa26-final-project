from uuid import uuid4

from lumiere.application.use_cases.profile import GetProfile
from lumiere.domain.access import GuestContext
from lumiere.domain.following import PersonIdentity
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import MovieIdentity
from tests.fakes.following import MemoryFollowing
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import sample_person
from tests.fakes.watchlist import MemoryWatchlist, sample_movie


async def test_get_profile_returns_both_lists_with_limits() -> None:
    context = GuestContext(uuid4(), "synthetic-ip")
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    following.profiles.add(context.profile_id)
    watchlist.profiles.add(context.profile_id)
    following.people[7] = sample_person(7)
    watchlist.movies[9] = sample_movie(9)
    async with following() as uow:
        await uow.follows.add(
            context.profile_id, PersonIdentity(CatalogProvider.TMDB, 7)
        )
        await uow.commit()
    async with watchlist() as uow:
        await uow.watchlist.add(
            context.profile_id, MovieIdentity(CatalogProvider.TMDB, 9), True
        )
        await uow.commit()
    factory = MemoryProfile(following, watchlist)
    profile = await GetProfile(factory).execute(context)
    assert profile.following.limit == 50
    assert profile.watchlist.limit == 100
    assert [p.provider_id for p in profile.following.people] == [7]
    assert [(m.provider_id, m.seen) for m in profile.watchlist.movies] == [(9, True)]
    assert factory.opened == 1


async def test_get_profile_empty_guest() -> None:
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    profile = await GetProfile(MemoryProfile(following, watchlist)).execute(
        GuestContext(uuid4(), "synthetic-ip")
    )
    assert profile.following.people == ()
    assert profile.watchlist.movies == ()
    assert (profile.following.limit, profile.watchlist.limit) == (50, 100)
