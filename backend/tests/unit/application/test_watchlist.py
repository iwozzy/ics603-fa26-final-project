from datetime import date
from typing import Any, cast
from uuid import uuid4

import pytest

from lumiere.application.use_cases.watchlist import (
    GUEST_WATCHLIST_LIMIT,
    RemoveMovie,
    SaveMovie,
    SetMovieSeen,
)
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import WatchlistFailed
from lumiere.domain.people import CatalogProvider
from lumiere.domain.timeline import MAX_MOVIE_ID
from lumiere.domain.watchlist import (
    MovieIdentity,
    StoredMovie,
    WatchlistMovie,
    WatchlistSnapshot,
)
from tests.fakes.watchlist import MemoryWatchlist, sample_movie


@pytest.fixture
def context() -> GuestContext:
    return GuestContext(uuid4(), "synthetic-ip")


@pytest.fixture
def store(context: GuestContext) -> MemoryWatchlist:
    store = MemoryWatchlist()
    store.profiles.add(context.profile_id)
    for i in range(1, GUEST_WATCHLIST_LIMIT + 3):
        store.movies[i] = sample_movie(i)
    return store


def identity(provider_id: int = 1) -> MovieIdentity:
    return MovieIdentity(CatalogProvider.TMDB, provider_id)


def ids(snapshot: WatchlistSnapshot) -> list[tuple[int, bool]]:
    return [(m.provider_id, m.seen) for m in snapshot.movies]


async def test_add_saves_unseen_and_returns_snapshot(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    result = await SaveMovie(store).execute(identity(), False, context)
    assert result == WatchlistSnapshot(
        movies=(
            WatchlistMovie(
                CatalogProvider.TMDB,
                1,
                "Movie 1",
                date(2013, 1, 1),
                None,
                None,
                False,
                1,
            ),
        ),
        limit=GUEST_WATCHLIST_LIMIT,
    )
    assert GUEST_WATCHLIST_LIMIT == 100
    assert store.commits == 1
    assert (
        store.operations.index("lock_profile")
        < store.operations.index("add")
        < store.operations.index("list_movies")
        < store.operations.index("commit")
    )


async def test_seen_on_unsaved_saves_seen(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    result = await SaveMovie(store).execute(identity(), True, context)
    assert result.movies[0].seen is True


async def test_seen_after_add_marks_seen_without_reordering(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    use_case = SaveMovie(store)
    await use_case.execute(identity(1), False, context)
    await use_case.execute(identity(2), False, context)
    result = await use_case.execute(identity(1), True, context)
    # Same release date: listed by title, and seen never moves a movie.
    assert ids(result) == [(1, True), (2, False)]


async def test_add_after_seen_keeps_seen(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    use_case = SaveMovie(store)
    await use_case.execute(identity(1), True, context)
    result = await use_case.execute(identity(1), False, context)
    assert ids(result) == [(1, True)]


@pytest.mark.parametrize(
    ("provider", "provider_id", "seen"),
    [
        ("imdb", 1, False),
        (CatalogProvider.TMDB, 0, False),
        (CatalogProvider.TMDB, 2**53, False),
        (CatalogProvider.TMDB, True, False),
        (CatalogProvider.TMDB, 1, 1),
        (CatalogProvider.TMDB, 1, None),
    ],
)
async def test_invalid_identity_rejected_before_storage(
    store: MemoryWatchlist,
    context: GuestContext,
    provider: Any,
    provider_id: Any,
    seen: Any,
) -> None:
    with pytest.raises(WatchlistFailed, match="invalid_identity"):
        await SaveMovie(store).execute(
            MovieIdentity(cast(CatalogProvider, provider), provider_id), seen, context
        )
    assert store.operations == []


async def test_missing_profile_fails_session(store: MemoryWatchlist) -> None:
    with pytest.raises(WatchlistFailed, match="session"):
        await SaveMovie(store).execute(
            identity(), False, GuestContext(uuid4(), "synthetic-ip")
        )
    assert store.commits == 0


async def test_missing_movie_fails_and_rolls_back(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    with pytest.raises(WatchlistFailed, match="missing_movie"):
        await SaveMovie(store).execute(identity(999), False, context)
    assert store.commits == 0
    assert store.rollbacks == 1
    assert not store.memberships


async def test_save_past_the_limit_rolls_back(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    use_case = SaveMovie(store)
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        await use_case.execute(identity(i), False, context)
    assert store.commits == GUEST_WATCHLIST_LIMIT
    with pytest.raises(WatchlistFailed, match="watchlist_limit"):
        await use_case.execute(identity(GUEST_WATCHLIST_LIMIT + 1), False, context)
    assert store.commits == GUEST_WATCHLIST_LIMIT
    assert len(store.memberships) == GUEST_WATCHLIST_LIMIT


async def test_mark_seen_at_cap_succeeds(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    use_case = SaveMovie(store)
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        await use_case.execute(identity(i), False, context)
    result = await use_case.execute(identity(5), True, context)
    assert store.commits == GUEST_WATCHLIST_LIMIT + 1
    assert len(result.movies) == GUEST_WATCHLIST_LIMIT
    assert (5, True) in ids(result)


async def test_remove_commits_without_locking(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    await SaveMovie(store).execute(identity(1), False, context)
    store.operations.clear()
    await RemoveMovie(store).execute(identity(1), context)
    assert store.operations == ["enter", "remove", "commit"]
    assert not store.memberships


async def test_remove_absent_is_noop_success(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    await SaveMovie(store).execute(identity(1), False, context)
    store.operations.clear()
    await RemoveMovie(store).execute(identity(999), context)
    await RemoveMovie(store).execute(identity(2), context)
    await RemoveMovie(store).execute(identity(1), GuestContext(uuid4(), "synthetic-ip"))
    assert store.operations == ["enter", "remove", "commit"] * 3
    assert len(store.memberships) == 1


async def test_set_seen_sets_both_ways_without_locking(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    save = SaveMovie(store)
    await save.execute(identity(1), True, context)
    await save.execute(identity(2), False, context)
    sequences = {key: sequence for key, (sequence, _) in store.memberships.items()}
    store.operations.clear()
    await SetMovieSeen(store).execute(identity(1), False, context)
    assert (await save.execute(identity(2), False, context)).movies[0].seen is False
    await SetMovieSeen(store).execute(identity(1), True, context)
    assert (await save.execute(identity(2), False, context)).movies[0].seen is True
    assert "set_seen" in store.operations
    assert store.operations[:3] == ["enter", "set_seen", "commit"]
    assert {
        key: sequence for key, (sequence, _) in store.memberships.items()
    } == sequences


async def test_set_seen_absent_is_noop_and_never_inserts(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    await SetMovieSeen(store).execute(identity(1), True, context)
    await SetMovieSeen(store).execute(identity(999), True, context)
    assert store.operations == ["enter", "set_seen", "commit"] * 2
    assert not store.memberships


@pytest.mark.parametrize(
    ("provider", "provider_id", "seen"),
    [
        ("imdb", 1, False),
        (CatalogProvider.TMDB, 0, False),
        (CatalogProvider.TMDB, 2**53, False),
        (CatalogProvider.TMDB, True, False),
        (CatalogProvider.TMDB, 1, 1),
        (CatalogProvider.TMDB, 1, None),
    ],
)
async def test_invalid_identity_or_seen_rejected(
    store: MemoryWatchlist,
    context: GuestContext,
    provider: Any,
    provider_id: Any,
    seen: Any,
) -> None:
    movie = MovieIdentity(cast(CatalogProvider, provider), provider_id)
    with pytest.raises(WatchlistFailed, match="invalid_identity"):
        await SetMovieSeen(store).execute(movie, seen, context)
    if type(seen) is bool:
        with pytest.raises(WatchlistFailed, match="invalid_identity"):
            await RemoveMovie(store).execute(movie, context)
    assert store.operations == []


async def test_on_committed_runs_once_after_each_save_commits(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    commits_seen: list[int] = []
    save = SaveMovie(store, on_committed=lambda: commits_seen.append(store.commits))
    await save.execute(identity(1), False, context)
    await save.execute(identity(1), True, context)
    assert commits_seen == [1, 2]


@pytest.mark.parametrize(
    ("provider_id", "fails_with"),
    [(999, "missing_movie"), (GUEST_WATCHLIST_LIMIT + 1, "watchlist_limit")],
)
async def test_on_committed_is_skipped_when_the_save_rolls_back(
    store: MemoryWatchlist, context: GuestContext, provider_id: int, fails_with: str
) -> None:
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        await SaveMovie(store).execute(identity(i), False, context)
    committed: list[None] = []
    save = SaveMovie(store, on_committed=lambda: committed.append(None))
    with pytest.raises(WatchlistFailed, match=fails_with):
        await save.execute(identity(provider_id), False, context)
    assert committed == []


async def test_on_committed_is_skipped_when_the_commit_fails(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    store.commit_error = RuntimeError("storage")
    committed: list[None] = []
    save = SaveMovie(store, on_committed=lambda: committed.append(None))
    with pytest.raises(RuntimeError, match="storage"):
        await save.execute(identity(), False, context)
    assert committed == []


async def test_on_committed_error_does_not_fail_the_save(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    def explode() -> None:
        raise RuntimeError("synthetic listener error")

    snapshot = await SaveMovie(store, on_committed=explode).execute(
        identity(), False, context
    )
    assert ids(snapshot) == [(1, False)]
    assert store.commits == 1


async def test_id_save_runs_on_committed(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    store.eligible.add(3)
    committed: list[int] = []
    save = SaveMovie(store, on_committed=lambda: committed.append(store.commits))
    result = await save.execute(StoredMovie(3), True, context)
    assert ids(result) == [(3, True)]
    assert [m.id for m in result.movies] == [3]
    assert committed == [1]


async def test_id_save_off_the_timeline_is_missing_movie(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    committed: list[None] = []
    save = SaveMovie(store, on_committed=lambda: committed.append(None))
    with pytest.raises(WatchlistFailed, match="missing_movie"):
        await save.execute(StoredMovie(3), False, context)
    assert store.commits == 0 and committed == []


async def test_id_remove_and_set_seen_address_the_stored_movie(
    store: MemoryWatchlist, context: GuestContext
) -> None:
    await SaveMovie(store).execute(identity(4), False, context)
    await SetMovieSeen(store).execute(StoredMovie(4), True, context)
    assert store.memberships[context.profile_id, 4][1] is True
    await RemoveMovie(store).execute(StoredMovie(4), context)
    assert not store.memberships


@pytest.mark.parametrize("movie_id", [0, -1, MAX_MOVIE_ID + 1, True, "4"])
async def test_invalid_stored_movie_is_invalid_identity(
    store: MemoryWatchlist, context: GuestContext, movie_id: Any
) -> None:
    store.eligible.add(4)
    target = StoredMovie(movie_id)
    with pytest.raises(WatchlistFailed, match="invalid_identity"):
        await SaveMovie(store).execute(target, False, context)
    with pytest.raises(WatchlistFailed, match="invalid_identity"):
        await SetMovieSeen(store).execute(target, True, context)
    with pytest.raises(WatchlistFailed, match="invalid_identity"):
        await RemoveMovie(store).execute(target, context)
    assert store.operations == []
