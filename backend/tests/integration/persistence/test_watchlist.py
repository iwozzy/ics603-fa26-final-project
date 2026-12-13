import asyncio
from collections.abc import Callable
from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from lumiere.adapters.outbound.persistence.models import (
    CreditRow,
    FollowRow,
    GuestProfileRow,
    MovieRow,
    PersonRow,
    WatchlistRow,
)
from lumiere.adapters.outbound.persistence.movies_repository import (
    PostgresMoviesRepository,
)
from lumiere.adapters.outbound.persistence.profile_unit_of_work import (
    PostgresProfileUnitOfWork,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.adapters.outbound.persistence.watchlist_unit_of_work import (
    PostgresWatchlistUnitOfWork,
)
from lumiere.application.use_cases.watchlist import (
    GUEST_WATCHLIST_LIMIT,
    RemoveMovie,
    SaveMovie,
    SetMovieSeen,
)
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import WatchlistFailed
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import (
    MovieIdentity,
    StoredMovie,
    WatchlistMovie,
    WatchlistSnapshot,
)
from tests.fakes.movie_search import sample_movie
from tests.integration.persistence.conftest import TEST_DATABASE_URL

Factory = Callable[[], PostgresWatchlistUnitOfWork]


def identity(i: int) -> MovieIdentity:
    return MovieIdentity(CatalogProvider.TMDB, i)


async def seed(
    factory: Factory, count: int = GUEST_WATCHLIST_LIMIT + 2
) -> GuestContext:
    context = GuestContext(uuid4(), "synthetic")
    async with factory() as uow:
        uow.session.add(GuestProfileRow(id=context.profile_id))
        await PostgresMoviesRepository(uow.session).upsert_batch(
            tuple(
                sample_movie(
                    i,
                    title=f"Movie {i}",
                    release_date=date(2013, 1, 1) + timedelta(days=i - 1),
                    provider_poster_path=None,
                )
                for i in range(1, count + 1)
            )
        )
        await uow.commit()
    return context


async def rows(factory: Factory) -> list[tuple[datetime, bool]]:
    async with factory() as uow:
        return [
            tuple(r)
            for r in (
                await uow.session.execute(
                    select(WatchlistRow.saved_at, WatchlistRow.seen)
                )
            ).all()
        ]


async def test_add_is_idempotent_and_preserves_saved_at(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows)
    async with watchlist_uows() as uow:
        assert await uow.watchlist.add(context.profile_id, identity(1), False)
        await uow.commit()
    before = await rows(watchlist_uows)
    async with watchlist_uows() as uow:
        assert await uow.watchlist.add(context.profile_id, identity(1), False)
        assert await uow.watchlist.add(context.profile_id, identity(1), True)
        await uow.commit()
    after = await rows(watchlist_uows)
    assert len(before) == len(after) == 1
    assert after[0][0] == before[0][0]
    assert after[0][1] is True


async def test_seen_never_cleared(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    await save.execute(identity(1), True, context)
    result = await save.execute(identity(1), False, context)
    assert result.movies[0].seen is True
    assert [seen for _, seen in await rows(watchlist_uows)] == [True]


async def test_add_reports_missing_movie(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    async with watchlist_uows() as uow:
        assert not await uow.watchlist.add(context.profile_id, identity(999), False)
        await uow.commit()
    assert await rows(watchlist_uows) == []


async def test_list_maps_fields(watchlist_uows: Factory) -> None:
    context = GuestContext(uuid4(), "synthetic")
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=context.profile_id))
        await PostgresMoviesRepository(uow.session).upsert_batch(
            (
                sample_movie(
                    1,
                    title="Dated",
                    overview="About it",
                    release_date=date(2013, 9, 4),
                    provider_poster_path="/p.jpg",
                ),
                sample_movie(
                    2,
                    title="Undated",
                    release_year=None,
                    release_date=None,
                    provider_poster_path=None,
                ),
            )
        )
        await uow.commit()
    save = SaveMovie(watchlist_uows)
    await save.execute(identity(1), False, context)
    result = await save.execute(identity(2), True, context)
    async with watchlist_uows() as uow:
        ids = dict(
            (await uow.session.execute(select(MovieRow.tmdb_id, MovieRow.id))).all()
        )
    assert result == WatchlistSnapshot(
        (
            WatchlistMovie(
                CatalogProvider.TMDB, 2, "Undated", None, None, None, True, ids[2]
            ),
            WatchlistMovie(
                CatalogProvider.TMDB,
                1,
                "Dated",
                date(2013, 9, 4),
                "https://image.tmdb.org/t/p/w92/p.jpg",
                "About it",
                False,
                ids[1],
            ),
        ),
        GUEST_WATCHLIST_LIMIT,
    )


async def test_list_orders_undated_first_then_newest_then_title_then_id(
    watchlist_uows: Factory,
) -> None:
    context = GuestContext(uuid4(), "synthetic")
    seeded = (
        (1, "Old", date(2013, 1, 1)),
        (2, "Zed", date(2020, 5, 1)),
        (3, "B", None),
        (4, "Alpha", date(2020, 5, 1)),
        (5, "A", None),
        (6, "Twin", date(2010, 1, 1)),
        (7, "Twin", date(2010, 1, 1)),
    )
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=context.profile_id))
        await PostgresMoviesRepository(uow.session).upsert_batch(
            tuple(
                sample_movie(
                    i, title=title, release_date=released, provider_poster_path=None
                )
                for i, title, released in seeded
            )
        )
        await uow.commit()
    save = SaveMovie(watchlist_uows)
    for i, _, _ in seeded:
        await save.execute(identity(i), False, context)
    async with watchlist_uows() as uow:
        listed = await uow.watchlist.list_movies(context.profile_id)
        twins = (
            await uow.session.scalars(
                text(
                    "SELECT tmdb_id FROM movies WHERE tmdb_id IN (6, 7) ORDER BY id DESC"
                )
            )
        ).all()
    assert [m.title for m in listed] == [
        "A",
        "B",
        "Alpha",
        "Zed",
        "Old",
        "Twin",
        "Twin",
    ]
    assert [m.provider_id for m in listed][5:] == list(twins)
    assert [m.release_date for m in listed] == [
        None,
        None,
        date(2020, 5, 1),
        date(2020, 5, 1),
        date(2013, 1, 1),
        date(2010, 1, 1),
        date(2010, 1, 1),
    ]


async def test_concurrent_saves_never_commit_past_the_limit(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    for i in range(1, GUEST_WATCHLIST_LIMIT):
        await save.execute(identity(i), False, context)
    results = await asyncio.wait_for(
        asyncio.gather(
            *(
                save.execute(identity(i), False, context)
                for i in (GUEST_WATCHLIST_LIMIT, GUEST_WATCHLIST_LIMIT + 1)
            ),
            return_exceptions=True,
        ),
        3,
    )
    assert len([r for r in results if isinstance(r, WatchlistSnapshot)]) == 1
    failures = [r for r in results if isinstance(r, WatchlistFailed)]
    assert len(failures) == 1 and failures[0].category == "watchlist_limit"
    assert len(await rows(watchlist_uows)) == GUEST_WATCHLIST_LIMIT


async def test_mark_seen_at_cap_succeeds(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        await save.execute(identity(i), False, context)
    result = await save.execute(identity(3), True, context)
    assert len(result.movies) == GUEST_WATCHLIST_LIMIT
    assert next(m for m in result.movies if m.provider_id == 3).seen is True
    assert len(await rows(watchlist_uows)) == GUEST_WATCHLIST_LIMIT


async def saved(factory: Factory) -> dict[int, tuple[datetime, bool]]:
    async with factory() as uow:
        rows = await uow.session.execute(
            text(
                "SELECT m.tmdb_id, w.saved_at, w.seen FROM watchlist w JOIN movies m ON m.id = w.movie_id"
            )
        )
        return {tmdb_id: (saved_at, seen) for tmdb_id, saved_at, seen in rows.all()}


async def test_remove_is_durable_repeatable_and_isolated(
    watchlist_uows: Factory,
) -> None:
    first = await seed(watchlist_uows)
    second = GuestContext(uuid4(), "synthetic")
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=second.profile_id))
        await uow.commit()
    save, remove = SaveMovie(watchlist_uows), RemoveMovie(watchlist_uows)
    await save.execute(identity(1), False, first)
    await save.execute(identity(1), True, second)
    await remove.execute(identity(1), first)
    await remove.execute(identity(1), first)
    await remove.execute(identity(999), first)
    async with watchlist_uows() as uow:
        assert await uow.watchlist.list_movies(first.profile_id) == ()
        assert [
            m.provider_id for m in await uow.watchlist.list_movies(second.profile_id)
        ] == [1]


async def test_set_seen_toggles_and_preserves_saved_at(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    save, set_seen = SaveMovie(watchlist_uows), SetMovieSeen(watchlist_uows)
    await save.execute(identity(1), False, context)
    await save.execute(identity(2), False, context)
    before = await saved(watchlist_uows)
    await set_seen.execute(identity(1), True, context)
    assert (await saved(watchlist_uows))[1] == (before[1][0], True)
    await set_seen.execute(identity(1), False, context)
    await set_seen.execute(identity(1), False, context)
    assert await saved(watchlist_uows) == before


async def test_set_seen_never_inserts(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    set_seen = SetMovieSeen(watchlist_uows)
    await set_seen.execute(identity(1), True, context)
    await set_seen.execute(identity(999), True, context)
    await set_seen.execute(identity(1), True, GuestContext(uuid4(), "synthetic"))
    assert await rows(watchlist_uows) == []


async def test_remove_frees_a_slot_at_cap(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        await save.execute(identity(i), False, context)
    await RemoveMovie(watchlist_uows).execute(identity(3), context)
    result = await save.execute(identity(GUEST_WATCHLIST_LIMIT + 1), False, context)
    assert len(result.movies) == GUEST_WATCHLIST_LIMIT
    assert 3 not in {m.provider_id for m in result.movies} and (
        GUEST_WATCHLIST_LIMIT + 1
    ) in {m.provider_id for m in result.movies}


async def test_profile_uow_is_repeatable_read_read_only(
    profile_uows: Callable[[], PostgresProfileUnitOfWork],
) -> None:
    async with profile_uows() as uow:
        assert (
            await uow.session.scalar(text("SHOW transaction_isolation"))
            == "repeatable read"
        )
        assert await uow.session.scalar(text("SHOW transaction_read_only")) == "on"
        assert await uow.follows.list_people(uuid4()) == ()
        assert await uow.watchlist.list_movies(uuid4()) == ()


async def test_list_movies_returns_movie_ids(watchlist_uows: Factory) -> None:
    context = await seed(watchlist_uows, count=3)
    save = SaveMovie(watchlist_uows)
    await save.execute(identity(2), False, context)
    async with watchlist_uows() as uow:
        listed = await uow.watchlist.list_movies(context.profile_id)
        movie_id = await uow.session.scalar(
            select(MovieRow.id).where(MovieRow.tmdb_id == 2)
        )
    assert [(m.provider_id, m.id) for m in listed] == [(2, movie_id)]


async def movie_ids(factory: Factory) -> dict[int, int]:
    async with factory() as uow:
        return dict(
            (await uow.session.execute(select(MovieRow.tmdb_id, MovieRow.id))).all()
        )


async def follow_credit(
    factory: Factory, context: GuestContext, movie_id: int, person_tmdb_id: int = 900
) -> None:
    async with factory() as uow:
        person = PersonRow(tmdb_id=person_tmdb_id, name=f"Person {person_tmdb_id}")
        uow.session.add(person)
        await uow.session.flush()
        uow.session.add_all(
            [
                FollowRow(profile_id=context.profile_id, person_id=person.id),
                CreditRow(
                    tmdb_id=f"credit-{person_tmdb_id}-{movie_id}",
                    movie_id=movie_id,
                    person_id=person.id,
                    credit_type="cast",
                ),
            ]
        )
        await uow.commit()


async def test_save_by_id_refuses_movie_off_the_timeline(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows, count=3)
    other = GuestContext(uuid4(), "synthetic-other")
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=other.profile_id))
        await uow.commit()
    ids = await movie_ids(watchlist_uows)
    # Movie 2 is on `other`'s timeline only: followed by them, saved by them.
    await follow_credit(watchlist_uows, other, ids[2])
    await SaveMovie(watchlist_uows).execute(identity(3), False, other)
    for tmdb_id in (1, 2, 3):
        async with watchlist_uows() as uow:
            assert not await uow.watchlist.add(
                context.profile_id, StoredMovie(ids[tmdb_id]), False
            )
            await uow.commit()
    with pytest.raises(WatchlistFailed, match="missing_movie"):
        await SaveMovie(watchlist_uows).execute(StoredMovie(ids[2]), False, context)
    with pytest.raises(WatchlistFailed, match="missing_movie"):
        await SaveMovie(watchlist_uows).execute(StoredMovie(10**12), False, context)
    async with watchlist_uows() as uow:
        owned = await uow.watchlist.list_movies(context.profile_id)
    assert owned == ()


async def test_save_by_id_refuses_an_undated_followed_movie(
    watchlist_uows: Factory,
) -> None:
    context = GuestContext(uuid4(), "synthetic")
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=context.profile_id))
        await PostgresMoviesRepository(uow.session).upsert_batch(
            (sample_movie(1, release_year=None, release_date=None),)
        )
        await uow.commit()
    ids = await movie_ids(watchlist_uows)
    await follow_credit(watchlist_uows, context, ids[1])
    with pytest.raises(WatchlistFailed, match="missing_movie"):
        await SaveMovie(watchlist_uows).execute(StoredMovie(ids[1]), False, context)


async def test_save_by_id_accepts_followed_movie_and_is_idempotent(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows, count=3)
    ids = await movie_ids(watchlist_uows)
    await follow_credit(watchlist_uows, context, ids[2])
    save = SaveMovie(watchlist_uows)
    first = await save.execute(StoredMovie(ids[2]), False, context)
    assert [(m.id, m.provider_id, m.seen) for m in first.movies] == [(ids[2], 2, False)]
    before = await rows(watchlist_uows)
    second = await save.execute(StoredMovie(ids[2]), True, context)
    third = await save.execute(StoredMovie(ids[2]), False, context)
    after = await rows(watchlist_uows)
    assert [(m.id, m.seen) for m in second.movies] == [(ids[2], True)]
    assert [(m.id, m.seen) for m in third.movies] == [(ids[2], True)]
    assert len(after) == 1 and after[0][0] == before[0][0]


async def test_save_by_id_accepts_a_movie_already_on_own_watchlist(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows, count=3)
    ids = await movie_ids(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    await save.execute(identity(1), False, context)
    result = await save.execute(StoredMovie(ids[1]), True, context)
    assert [(m.id, m.seen) for m in result.movies] == [(ids[1], True)]


async def test_remove_and_set_seen_by_id_touch_only_own_rows(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows, count=3)
    other = GuestContext(uuid4(), "synthetic-other")
    async with watchlist_uows() as uow:
        uow.session.add(GuestProfileRow(id=other.profile_id))
        await uow.commit()
    ids = await movie_ids(watchlist_uows)
    save = SaveMovie(watchlist_uows)
    for guest in (context, other):
        await save.execute(identity(1), False, guest)
        await save.execute(identity(2), False, guest)
    await SetMovieSeen(watchlist_uows).execute(StoredMovie(ids[1]), True, context)
    await RemoveMovie(watchlist_uows).execute(StoredMovie(ids[2]), context)
    async with watchlist_uows() as uow:
        mine = await uow.watchlist.list_movies(context.profile_id)
        theirs = await uow.watchlist.list_movies(other.profile_id)
    assert [(m.id, m.seen) for m in mine] == [(ids[1], True)]
    assert sorted((m.id, m.seen) for m in theirs) == sorted(
        [(ids[1], False), (ids[2], False)]
    )


async def test_embedded_movie_lists_unchanged_and_embedding_is_not_loadable(
    watchlist_uows: Factory,
) -> None:
    context = await seed(watchlist_uows, count=2)
    await SaveMovie(watchlist_uows).execute(identity(1), False, context)
    async with watchlist_uows() as uow:
        await uow.session.execute(
            text(
                "UPDATE movies SET embedding = "
                "array_fill(0.01::real, ARRAY[1536])::vector WHERE tmdb_id = 1"
            )
        )
        await uow.commit()
    async with watchlist_uows() as uow:
        listed = await uow.watchlist.list_movies(context.profile_id)
        assert [(m.provider_id, m.title, m.release_date) for m in listed] == [
            (1, "Movie 1", date(2013, 1, 1))
        ]
        movie = await uow.session.scalar(select(MovieRow).where(MovieRow.tmdb_id == 1))
        assert movie is not None
        with pytest.raises(InvalidRequestError):
            _ = movie.embedding


async def test_profile_snapshot_does_not_leak_to_next_checkout(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    engine = create_async_engine(TEST_DATABASE_URL, pool_size=1, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with PostgresProfileUnitOfWork(factory) as profile:
            pid = await profile.session.scalar(text("SELECT pg_backend_pid()"))
        async with PostgresAccessUnitOfWork(factory) as access:
            assert await access.session.scalar(text("SELECT pg_backend_pid()")) == pid
            assert (
                await access.session.scalar(text("SHOW transaction_isolation"))
                == "read committed"
            )
            assert (
                await access.session.scalar(text("SHOW transaction_read_only")) == "off"
            )
    finally:
        await engine.dispose()
