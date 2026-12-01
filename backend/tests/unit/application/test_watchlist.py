from datetime import date
from typing import Any, cast
from uuid import uuid4

import pytest

from lumiere.application.use_cases.watchlist import GUEST_WATCHLIST_LIMIT, SaveMovie
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import WatchlistFailed
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import MovieIdentity, WatchlistMovie, WatchlistSnapshot
from tests.fakes.watchlist import MemoryWatchlist, sample_movie


@pytest.fixture
def context() -> GuestContext:
    return GuestContext(uuid4(), 'synthetic-ip')


@pytest.fixture
def store(context: GuestContext) -> MemoryWatchlist:
    store = MemoryWatchlist()
    store.profiles.add(context.profile_id)
    for i in range(1, 13):
        store.movies[i] = sample_movie(i)
    return store


def identity(provider_id: int = 1) -> MovieIdentity:
    return MovieIdentity(CatalogProvider.TMDB, provider_id)


def ids(snapshot: WatchlistSnapshot) -> list[tuple[int, bool]]:
    return [(m.provider_id, m.seen) for m in snapshot.movies]


async def test_add_saves_unseen_and_returns_snapshot(store: MemoryWatchlist, context: GuestContext) -> None:
    result = await SaveMovie(store).execute(identity(), False, context)
    assert result == WatchlistSnapshot(movies=(WatchlistMovie(CatalogProvider.TMDB, 1, 'Movie 1', date(2013, 1, 1), None, None, False),),
                                       limit=10)
    assert GUEST_WATCHLIST_LIMIT == 10
    assert store.commits == 1
    assert store.operations.index('lock_profile') < store.operations.index('add') < store.operations.index('list_movies') < store.operations.index('commit')


async def test_seen_on_unsaved_saves_seen(store: MemoryWatchlist, context: GuestContext) -> None:
    result = await SaveMovie(store).execute(identity(), True, context)
    assert result.movies[0].seen is True


async def test_seen_after_add_marks_seen_without_reordering(store: MemoryWatchlist, context: GuestContext) -> None:
    use_case = SaveMovie(store)
    await use_case.execute(identity(1), False, context)
    await use_case.execute(identity(2), False, context)
    result = await use_case.execute(identity(1), True, context)
    # Same release date: listed by title, and seen never moves a movie.
    assert ids(result) == [(1, True), (2, False)]


async def test_add_after_seen_keeps_seen(store: MemoryWatchlist, context: GuestContext) -> None:
    use_case = SaveMovie(store)
    await use_case.execute(identity(1), True, context)
    result = await use_case.execute(identity(1), False, context)
    assert ids(result) == [(1, True)]


@pytest.mark.parametrize(('provider', 'provider_id', 'seen'), [
    ('imdb', 1, False),
    (CatalogProvider.TMDB, 0, False),
    (CatalogProvider.TMDB, 2**53, False),
    (CatalogProvider.TMDB, True, False),
    (CatalogProvider.TMDB, 1, 1),
    (CatalogProvider.TMDB, 1, None),
])
async def test_invalid_identity_rejected_before_storage(store: MemoryWatchlist, context: GuestContext,
                                                       provider: Any, provider_id: Any, seen: Any) -> None:
    with pytest.raises(WatchlistFailed, match='invalid_identity'):
        await SaveMovie(store).execute(MovieIdentity(cast(CatalogProvider, provider), provider_id), seen, context)
    assert store.operations == []


async def test_missing_profile_fails_session(store: MemoryWatchlist) -> None:
    with pytest.raises(WatchlistFailed, match='session'):
        await SaveMovie(store).execute(identity(), False, GuestContext(uuid4(), 'synthetic-ip'))
    assert store.commits == 0


async def test_missing_movie_fails_and_rolls_back(store: MemoryWatchlist, context: GuestContext) -> None:
    with pytest.raises(WatchlistFailed, match='missing_movie'):
        await SaveMovie(store).execute(identity(999), False, context)
    assert store.commits == 0
    assert store.rollbacks == 1
    assert not store.memberships


async def test_eleventh_movie_rolls_back(store: MemoryWatchlist, context: GuestContext) -> None:
    use_case = SaveMovie(store)
    for i in range(1, 11):
        await use_case.execute(identity(i), False, context)
    assert store.commits == 10
    with pytest.raises(WatchlistFailed, match='watchlist_limit'):
        await use_case.execute(identity(11), False, context)
    assert store.commits == 10
    assert len(store.memberships) == 10


async def test_mark_seen_at_cap_succeeds(store: MemoryWatchlist, context: GuestContext) -> None:
    use_case = SaveMovie(store)
    for i in range(1, 11):
        await use_case.execute(identity(i), False, context)
    result = await use_case.execute(identity(5), True, context)
    assert store.commits == 11
    assert len(result.movies) == 10
    assert (5, True) in ids(result)
