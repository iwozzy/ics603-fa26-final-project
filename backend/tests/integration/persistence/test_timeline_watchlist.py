from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete

from lumiere.adapters.outbound.persistence.models import (
    CreditRow,
    MovieRow,
    WatchlistRow,
)
from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
    PostgresTimelineUnitOfWork,
)
from lumiere.domain.timeline import TimelineRequest
from tests.integration.persistence.test_timeline import (
    FUTURE,
    PAST,
    TimelineUows,
    ids,
    read,
    seed_owners,
)
from tests.integration.persistence.test_timeline_search import (
    E0,
    E1,
    QUERY,
    add_movie,
    search,
)
from tests.integration.persistence.test_timeline_search import (
    ids as search_ids,
)


async def watchlist_only(
    uow: PostgresTimelineUnitOfWork,
    tmdb_id: int,
    release_date: date | None,
    *,
    embedding: list[float] | None = None,
) -> int:
    movie = MovieRow(
        tmdb_id=tmdb_id,
        title=f"Saved {tmdb_id}",
        overview=f"Overview {tmdb_id}",
        release_date=release_date,
        embedding=embedding,
    )
    uow.session.add(movie)
    await uow.session.flush()
    return movie.id


async def followed(
    uow: PostgresTimelineUnitOfWork, tmdb_id: int, release_date: date
) -> int:
    movie = MovieRow(
        tmdb_id=tmdb_id, title=f"Movie {tmdb_id}", release_date=release_date
    )
    uow.session.add(movie)
    await uow.session.flush()
    uow.session.add(
        CreditRow(
            tmdb_id=f"cast-{tmdb_id}",
            movie_id=movie.id,
            person_id=1,
            credit_type="cast",
        )
    )
    await uow.session.flush()
    return movie.id


async def save(
    uow: PostgresTimelineUnitOfWork, profile_id: UUID, *movie_ids: int
) -> None:
    uow.session.add_all(
        [
            WatchlistRow(profile_id=profile_id, movie_id=movie_id)
            for movie_id in movie_ids
        ]
    )
    await uow.session.flush()


async def test_watchlist_only_movie_joins_followed_movies_in_date_order(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        older = await followed(uow, 1, PAST - timedelta(days=2))
        middle = await watchlist_only(uow, 2, PAST - timedelta(days=1))
        newer = await followed(uow, 3, PAST)
        await save(uow, owner.profile_id, middle)
        await uow.commit()

    page = await read(timeline_uows, owner)
    assert ids(page) == [newer, middle, older]


async def test_watchlist_only_future_movie_opens_the_future_edge(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        past = await followed(uow, 1, PAST)
        future = await watchlist_only(uow, 2, FUTURE)
        await save(uow, owner.profile_id, future)
        await uow.commit()

    page = await read(timeline_uows, owner)
    assert ids(page) == [past] and page.newer_cursor is not None
    newer = await read(
        timeline_uows, owner, TimelineRequest(20, page.newer_cursor, "newer")
    )
    assert ids(newer) == [future]


async def test_mixed_sources_page_both_directions_without_gaps(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        first = await followed(uow, 1, PAST)
        second = await watchlist_only(uow, 2, PAST)
        third = await followed(uow, 3, PAST)
        fourth = await watchlist_only(uow, 4, PAST)
        await save(uow, owner.profile_id, second, fourth)
        await uow.commit()

    top = await read(timeline_uows, owner, TimelineRequest(limit=2))
    assert ids(top) == [fourth, third] and top.older_cursor

    older = await read(
        timeline_uows, owner, TimelineRequest(2, top.older_cursor, "older")
    )
    assert ids(older) == [second, first]
    assert older.older_cursor is None and older.newer_cursor

    back = await read(
        timeline_uows, owner, TimelineRequest(2, older.newer_cursor, "newer")
    )
    assert ids(back) == [fourth, third]

    anchored = await read(
        timeline_uows, owner, TimelineRequest(anchor_date=PAST, anchor_id=third)
    )
    assert ids(anchored) == [fourth, third, second, first]
    assert anchored.anchor_index == 1


async def test_followed_and_saved_movie_appears_once(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        movie = await followed(uow, 1, PAST)
        await save(uow, owner.profile_id, movie)
        await uow.commit()

    assert ids(await read(timeline_uows, owner)) == [movie]


async def test_undated_watchlist_movie_is_excluded(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        dated = await followed(uow, 1, PAST)
        undated = await watchlist_only(uow, 2, None)
        await save(uow, owner.profile_id, undated)
        await uow.commit()

    page = await read(timeline_uows, owner)
    assert ids(page) == [dated]
    assert page.newer_cursor is None and page.older_cursor is None


async def test_other_guests_watchlist_never_leaks(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, other = await seed_owners(uow)
        theirs = await watchlist_only(uow, 1, PAST)
        await save(uow, other.profile_id, theirs)
        await uow.commit()

    assert theirs not in ids(await read(timeline_uows, owner))
    assert ids(await read(timeline_uows, other)) == [theirs]


async def test_removing_from_watchlist_drops_only_watchlist_only_movies(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        saved_only = await watchlist_only(uow, 1, PAST)
        saved_and_followed = await followed(uow, 2, PAST)
        await save(uow, owner.profile_id, saved_only, saved_and_followed)
        await uow.commit()
    assert ids(await read(timeline_uows, owner)) == [saved_and_followed, saved_only]

    async with timeline_uows() as uow:
        await uow.session.execute(
            delete(WatchlistRow).where(WatchlistRow.profile_id == owner.profile_id)
        )
        await uow.commit()
    assert ids(await read(timeline_uows, owner)) == [saved_and_followed]


async def test_storyline_search_finds_embedded_watchlist_only_movie(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        saved = await watchlist_only(uow, 1, PAST, embedding=E0)
        await add_movie(uow, 2, PAST, E1)
        await save(uow, owner.profile_id, saved)
        await uow.commit()

    page = await search(timeline_uows, owner, TimelineRequest(q=QUERY))
    assert search_ids(page) == [saved]
