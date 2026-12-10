import math
from datetime import date

from lumiere.adapters.inbound.http.timeline_cursor import Base64TimelineCursorCodec
from lumiere.adapters.outbound.persistence.models import CreditRow, MovieRow
from lumiere.adapters.outbound.persistence.timeline_repository import (
    _SEARCH_STATEMENTS,
    _STATEMENTS,
)
from lumiere.application.use_cases.list_timeline import ListTimeline
from lumiere.domain.access import GuestContext
from lumiere.domain.timeline import TimelinePage, TimelineRequest
from tests.fakes.timeline import FakeQueryEmbedder
from tests.integration.persistence.test_timeline import (
    FUTURE,
    PAST,
    TimelineUows,
    seed_owners,
)

DIMENSIONS = 1536
QUERY = "a pilot trains a team"


def vector(*leading: float) -> list[float]:
    return [*leading] + [0.0] * (DIMENSIONS - len(leading))


E0 = vector(1.0)
E1 = vector(0.0, 1.0)
# Cosine with E0 is 2/5: every component and both norms are exact in float4, so
# the similarity is exactly 0.4 and sits on the inclusive threshold.
AT_THRESHOLD = vector(2.0, 4.0, 2.0, 1.0)
BELOW_THRESHOLD = vector(0.39, math.sqrt(1 - 0.39**2))


async def add_movie(
    uow: object,
    tmdb_id: int,
    release_date: date,
    embedding: list[float] | None,
    *,
    person_id: int = 1,
) -> int:
    from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
        PostgresTimelineUnitOfWork,
    )

    assert isinstance(uow, PostgresTimelineUnitOfWork)
    movie = MovieRow(
        tmdb_id=tmdb_id,
        title=f"Movie {tmdb_id}",
        overview=f"Overview {tmdb_id}",
        release_date=release_date,
        embedding=embedding,
    )
    uow.session.add(movie)
    await uow.session.flush()
    uow.session.add(
        CreditRow(
            tmdb_id=f"credit-{tmdb_id}",
            movie_id=movie.id,
            person_id=person_id,
            credit_type="cast",
        )
    )
    await uow.session.flush()
    return movie.id


async def search(
    factory: TimelineUows, owner: GuestContext, request: TimelineRequest
) -> TimelinePage:
    return await ListTimeline(
        factory, Base64TimelineCursorCodec(), FakeQueryEmbedder(tuple(E0))
    ).execute(request, owner)


def ids(page: TimelinePage) -> list[int]:
    return [item.id for item in page.items]


async def test_filter_includes_threshold_and_excludes_below_and_unembedded(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        exact = await add_movie(uow, 1, date(2020, 1, 5), E0)
        boundary = await add_movie(uow, 2, date(2020, 1, 4), AT_THRESHOLD)
        await add_movie(uow, 3, date(2020, 1, 3), BELOW_THRESHOLD)
        await add_movie(uow, 4, date(2020, 1, 2), E1)
        await add_movie(uow, 5, date(2020, 1, 1), None)
        await uow.commit()

    page = await search(timeline_uows, owner, TimelineRequest(q=QUERY))
    assert ids(page) == [exact, boundary]
    unfiltered = await ListTimeline(
        timeline_uows, Base64TimelineCursorCodec(), FakeQueryEmbedder()
    ).execute(TimelineRequest(), owner)
    assert len(unfiltered.items) == 5


async def test_filtered_results_keep_date_order_and_start_at_today(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        future_match = await add_movie(uow, 1, FUTURE, E0)
        await add_movie(uow, 2, date(2100, 1, 1), E1)
        newer_past = await add_movie(uow, 3, PAST, AT_THRESHOLD)
        older_past = await add_movie(uow, 4, date(2001, 1, 1), E0)
        await add_movie(uow, 5, date(2010, 1, 1), E1)
        await uow.commit()

    page = await search(timeline_uows, owner, TimelineRequest(q=QUERY))
    assert ids(page) == [newer_past, older_past]
    assert page.older_cursor is None and page.newer_cursor is not None
    assert Base64TimelineCursorCodec().decode(
        page.newer_cursor, owner.profile_id, QUERY
    ).kind == ("future_boundary")
    future = await search(
        timeline_uows,
        owner,
        TimelineRequest(q=QUERY, cursor=page.newer_cursor, direction="newer"),
    )
    assert ids(future) == [future_match]
    assert future.newer_cursor is None and future.older_cursor is not None


async def test_filtered_paging_older_newer_future_boundary_and_anchored(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        await add_movie(uow, 1, date(2199, 6, 1), E1)
        future_match = await add_movie(uow, 2, date(2199, 1, 1), E0)
        await add_movie(uow, 3, date(2023, 6, 1), E1)
        first = await add_movie(uow, 4, date(2023, 1, 1), E0)
        await add_movie(uow, 5, date(2022, 6, 1), None)
        second = await add_movie(uow, 6, date(2022, 1, 1), AT_THRESHOLD)
        await add_movie(uow, 7, date(2021, 6, 1), BELOW_THRESHOLD)
        third = await add_movie(uow, 8, date(2021, 1, 1), E0)
        await add_movie(uow, 9, date(2020, 1, 1), E1)
        await uow.commit()

    top = await search(timeline_uows, owner, TimelineRequest(limit=1, q=QUERY))
    assert ids(top) == [first]
    assert top.older_cursor and top.newer_cursor

    middle = await search(
        timeline_uows,
        owner,
        TimelineRequest(limit=1, q=QUERY, cursor=top.older_cursor, direction="older"),
    )
    assert ids(middle) == [second]
    assert middle.older_cursor and middle.newer_cursor

    bottom = await search(
        timeline_uows,
        owner,
        TimelineRequest(
            limit=1, q=QUERY, cursor=middle.older_cursor, direction="older"
        ),
    )
    assert ids(bottom) == [third]
    assert bottom.older_cursor is None and bottom.newer_cursor

    back = await search(
        timeline_uows,
        owner,
        TimelineRequest(
            limit=1, q=QUERY, cursor=bottom.newer_cursor, direction="newer"
        ),
    )
    assert ids(back) == [second]
    assert back.older_cursor and back.newer_cursor

    future = await search(
        timeline_uows,
        owner,
        TimelineRequest(limit=1, q=QUERY, cursor=top.newer_cursor, direction="newer"),
    )
    assert ids(future) == [future_match]
    assert future.newer_cursor is None and future.older_cursor

    anchored = await search(
        timeline_uows,
        owner,
        TimelineRequest(
            limit=1, q=QUERY, anchor_date=date(2022, 1, 1), anchor_id=second
        ),
    )
    assert ids(anchored) == [first, second]
    assert anchored.anchor_index == 1
    assert anchored.older_cursor and anchored.newer_cursor


async def test_opposite_probes_ignore_non_matching_movies(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        await add_movie(uow, 1, FUTURE, E1)
        only = await add_movie(uow, 2, PAST, E0)
        await add_movie(uow, 3, date(2001, 1, 1), BELOW_THRESHOLD)
        await uow.commit()

    page = await search(timeline_uows, owner, TimelineRequest(q=QUERY))
    assert ids(page) == [only]
    assert page.newer_cursor is None and page.older_cursor is None


def test_unfiltered_statements_unchanged() -> None:
    assert set(_STATEMENTS) == set(_SEARCH_STATEMENTS)
    for mode, statement in _STATEMENTS.items():
        assert "<=>" not in statement.text
        assert "query_embedding" not in statement.text
        searched = _SEARCH_STATEMENTS[mode].text
        assert searched.count("<=>") == statement.text.count("follows.profile_id")
        assert (
            searched.replace(
                "\n    AND movies.embedding IS NOT NULL"
                "\n    AND 1 - (movies.embedding <=> :query_embedding) >= 0.4\n",
                "\n",
            )
            == statement.text
        )


async def test_other_guests_matches_never_leak(
    timeline_uows: TimelineUows,
) -> None:
    async with timeline_uows() as uow:
        owner, other = await seed_owners(uow)
        mine = await add_movie(uow, 1, PAST, E0)
        await add_movie(uow, 2, PAST, E0, person_id=3)
        await uow.commit()

    assert ids(await search(timeline_uows, owner, TimelineRequest(q=QUERY))) == [mine]
    theirs = await search(timeline_uows, other, TimelineRequest(q=QUERY))
    assert mine not in ids(theirs) and len(theirs.items) == 1
