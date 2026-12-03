import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import NamedTuple, cast

import pytest
from sqlalchemy import event, select

from lumiere.adapters.outbound.persistence.models import CreditRow, MovieRow, PersonRow
from lumiere.adapters.outbound.persistence.movies_unit_of_work import (
    PostgresMoviesUnitOfWork,
)
from lumiere.domain.people import CatalogProvider
from tests.fakes.movie_search import sample_movie

type MoviesUows = Callable[[], PostgresMoviesUnitOfWork]


async def capture_statements(
    uow: PostgresMoviesUnitOfWork, params: list[object] | None = None
) -> list[str]:
    statements: list[str] = []
    connection = await uow.session.connection()

    def capture(
        conn: object,
        cursor: object,
        stmt: str,
        parameters: object,
        context: object,
        many: bool,
    ) -> None:
        statements.append(stmt)
        if params is not None:
            params.append(parameters)

    event.listen(connection.sync_connection, "before_cursor_execute", capture)
    return statements


class Stored(NamedTuple):
    id: int
    tmdb_id: int
    title: str
    overview: str | None
    tmdb_poster_path: str | None
    release_date: date | None
    tmdb_last_credits_hydration: datetime | None


async def stored(movies_uows: MoviesUows) -> list[Stored]:
    async with movies_uows() as uow:
        rows = (
            await uow.session.scalars(select(MovieRow).order_by(MovieRow.tmdb_id))
        ).all()
        return [
            Stored(
                r.id,
                r.tmdb_id,
                r.title,
                r.overview,
                r.tmdb_poster_path,
                r.release_date,
                r.tmdb_last_credits_hydration,
            )
            for r in rows
        ]


async def test_batch_is_one_insert_statement_sorted_and_deduplicated(
    movies_uows: MoviesUows,
) -> None:
    async with movies_uows() as uow:
        statements = await capture_statements(uow)
        await uow.movies.upsert_batch(
            (
                sample_movie(2, title="First"),
                sample_movie(1),
                sample_movie(2, title="Second"),
            )
        )
        await uow.commit()
    assert len(statements) == 1 and "INSERT INTO movies" in statements[0]
    assert "RETURNING" not in statements[0] and "SELECT" not in statements[0]
    rows = await stored(movies_uows)
    assert [(r.tmdb_id, r.title) for r in rows] == [(1, "About Time"), (2, "First")]


async def test_conflict_overwrites_every_summary_field_including_nulls(
    movies_uows: MoviesUows,
) -> None:
    stamp = datetime(2026, 11, 1, 12, tzinfo=UTC)
    async with movies_uows() as uow:
        movie = MovieRow(
            tmdb_id=122906,
            title="Old",
            overview="Old",
            tmdb_poster_path="/old.jpg",
            release_date=date(2013, 6, 27),
            tmdb_last_credits_hydration=stamp,
        )
        person = PersonRow(tmdb_id=1, name="Actor")
        uow.session.add_all([movie, person])
        await uow.session.flush()
        uow.session.add(
            CreditRow(
                tmdb_id="cast-1",
                movie_id=movie.id,
                person_id=person.id,
                credit_type="cast",
            )
        )
        await uow.commit()
        movie_id = movie.id
    async with movies_uows() as uow:
        await uow.movies.upsert_batch(
            (
                sample_movie(
                    122906,
                    title="New",
                    overview=None,
                    release_date=None,
                    provider_poster_path=None,
                ),
            )
        )
        await uow.commit()
    [row] = await stored(movies_uows)
    assert row.id == movie_id
    assert row.title == "New"
    assert row.overview is row.tmdb_poster_path is row.release_date is None
    assert row.tmdb_last_credits_hydration == stamp
    async with movies_uows() as uow:
        credit = (await uow.session.scalars(select(CreditRow))).one()
        assert credit.movie_id == movie_id


async def test_insert_stores_bare_path_and_exact_date(movies_uows: MoviesUows) -> None:
    async with movies_uows() as uow:
        await uow.movies.upsert_batch(
            (
                sample_movie(
                    7,
                    poster_image_url="https://image.tmdb.org/t/p/w92/a.jpg",
                    overview="Plot",
                    release_date=date(2024, 2, 29),
                    provider_poster_path="/a.jpg",
                ),
            )
        )
        await uow.commit()
    [row] = await stored(movies_uows)
    assert (row.tmdb_poster_path, row.release_date, row.overview) == (
        "/a.jpg",
        date(2024, 2, 29),
        "Plot",
    )
    assert row.tmdb_last_credits_hydration is None


async def test_overlapping_batches_in_opposite_order_both_commit(
    movies_uows: MoviesUows,
) -> None:
    async def write(ids: tuple[int, ...]) -> None:
        async with movies_uows() as uow:
            await uow.movies.upsert_batch(tuple(sample_movie(i) for i in ids))
            await uow.commit()

    await asyncio.wait_for(asyncio.gather(write((1, 2, 3)), write((3, 2, 1))), 3)
    before = {r.tmdb_id: r.id for r in await stored(movies_uows)}
    assert set(before) == {1, 2, 3}
    await asyncio.wait_for(asyncio.gather(write((2, 1)), write((3, 2))), 3)
    assert {r.tmdb_id: r.id for r in await stored(movies_uows)} == before


async def test_empty_batch_issues_no_statement(movies_uows: MoviesUows) -> None:
    async with movies_uows() as uow:
        statements = await capture_statements(uow)
        await uow.movies.upsert_batch(())
        await uow.commit()
    assert statements == []


async def test_non_tmdb_provider_is_rejected(movies_uows: MoviesUows) -> None:
    foreign = replace(sample_movie(1), provider=cast(CatalogProvider, "other"))
    async with movies_uows() as uow:
        with pytest.raises(ValueError, match="unsupported provider"):
            await uow.movies.upsert_batch((sample_movie(2), foreign))
    assert await stored(movies_uows) == []


async def test_values_are_bound_in_ascending_tmdb_id_order(
    movies_uows: MoviesUows,
) -> None:
    # Row-lock order must follow tmdb_id regardless of provider order (deadlock avoidance).
    params: list[object] = []
    async with movies_uows() as uow:
        await capture_statements(uow, params)
        await uow.movies.upsert_batch(
            (
                sample_movie(30),
                sample_movie(10),
                sample_movie(20),
                sample_movie(10, title="Dup"),
            )
        )
        await uow.commit()
    [bound] = params
    assert isinstance(bound, dict)
    tmdb_ids = [
        value
        for key, value in sorted(
            bound.items(), key=lambda item: int(item[0].rsplit("_m", 1)[1])
        )
        if key.startswith("tmdb_id_m")
    ]
    assert tmdb_ids == [10, 20, 30]
