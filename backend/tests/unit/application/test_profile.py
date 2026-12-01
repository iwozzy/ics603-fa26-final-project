from types import TracebackType
from typing import Self
from uuid import uuid4

from lumiere.application.ports.following import FollowingRepository
from lumiere.application.ports.watchlist import WatchlistRepository
from lumiere.application.use_cases.profile import GetProfile
from lumiere.domain.access import GuestContext
from lumiere.domain.following import PersonIdentity
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import MovieIdentity
from tests.fakes.following import MemoryFollowing
from tests.fakes.search import sample_person
from tests.fakes.watchlist import MemoryWatchlist, sample_movie


class FakeProfileUnitOfWork:
    def __init__(self, following: MemoryFollowing, watchlist: MemoryWatchlist) -> None:
        self.follows: FollowingRepository = following()
        self.watchlist: WatchlistRepository = watchlist()
        self.entered = 0

    async def __aenter__(self) -> Self:
        self.entered += 1
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None,
                        exc: BaseException | None, tb: TracebackType | None) -> None:
        return None


async def test_get_profile_returns_both_lists_with_limits() -> None:
    context = GuestContext(uuid4(), 'synthetic-ip')
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    following.profiles.add(context.profile_id)
    watchlist.profiles.add(context.profile_id)
    following.people[7] = sample_person(7)
    watchlist.movies[9] = sample_movie(9)
    async with following() as uow:
        await uow.follows.add(context.profile_id, PersonIdentity(CatalogProvider.TMDB, 7))
        await uow.commit()
    async with watchlist() as uow:
        await uow.watchlist.add(context.profile_id, MovieIdentity(CatalogProvider.TMDB, 9), True)
        await uow.commit()
    uows: list[FakeProfileUnitOfWork] = []

    def factory() -> FakeProfileUnitOfWork:
        uows.append(FakeProfileUnitOfWork(following, watchlist))
        return uows[-1]

    profile = await GetProfile(factory).execute(context)
    assert profile.following.limit == 3
    assert profile.watchlist.limit == 10
    assert [p.provider_id for p in profile.following.people] == [7]
    assert [(m.provider_id, m.seen) for m in profile.watchlist.movies] == [(9, True)]
    assert len(uows) == 1


async def test_get_profile_empty_guest() -> None:
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    profile = await GetProfile(lambda: FakeProfileUnitOfWork(following, watchlist)).execute(
        GuestContext(uuid4(), 'synthetic-ip'))
    assert profile.following.people == ()
    assert profile.watchlist.movies == ()
    assert (profile.following.limit, profile.watchlist.limit) == (3, 10)
