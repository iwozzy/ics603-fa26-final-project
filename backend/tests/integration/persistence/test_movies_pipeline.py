import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import select

from lumiere.adapters.outbound.clients.tmdb_movies.client import TMDBMovieCatalog
from lumiere.adapters.outbound.persistence.models import MovieRow
from lumiere.adapters.outbound.persistence.movies_unit_of_work import (
    PostgresMoviesUnitOfWork,
)
from lumiere.adapters.outbound.persistence.pools import PoolRegistry
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.application.movies_writer import MoviesWriter
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.domain.access import GuestContext
from tests.fakes.gate import AdmittingGate
from tests.fakes.search import FakeAdmission, FakeClock
from tests.integration.persistence.conftest import TEST_DATABASE_URL

FIXTURE = (
    Path(__file__).resolve().parents[4] / "docs/samples/api/tmdb/v3/search/movie.json"
)


async def test_real_provider_to_movie_writer_pool_pipeline(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    registry = PoolRegistry()
    pool = registry.register("movie_writer", TEST_DATABASE_URL)

    def movies_uows() -> PostgresMoviesUnitOfWork:
        return PostgresMoviesUnitOfWork(pool.sessions)

    stamp = datetime(2026, 11, 1, 12, tzinfo=UTC)
    async with movies_uows() as seed:
        seed.session.add(
            MovieRow(
                tmdb_id=122906,
                title="Stale",
                release_date=date(2000, 1, 1),
                tmdb_last_credits_hydration=stamp,
            )
        )
        await seed.commit()
    async with movies_uows() as uow:
        seeded_id = (
            await uow.session.scalars(
                select(MovieRow.id).where(MovieRow.tmdb_id == 122906)
            )
        ).one()
    writer = MoviesWriter(movies_uows)
    writer.start()
    try:
        payload = json.loads(FIXTURE.read_text())
        async with httpx.AsyncClient(
            base_url="https://provider.test",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)),
        ) as client:
            search = SearchMovies(
                TMDBMovieCatalog(client),
                AdmittingGate(FakeAdmission(), FakeClock()),
                writer,
            )
            await search.execute("About Time", GuestContext(uuid4(), "synthetic"))
            await writer.drain()
            async with movies_uows() as uow:
                rows = {
                    row.tmdb_id: row
                    for row in (await uow.session.scalars(select(MovieRow))).all()
                }
                assert set(rows) == {
                    122906,
                    593954,
                    22494,
                    1839678,
                    763957,
                    1360882,
                    1624269,
                }
                about = rows[122906]
                assert about.id == seeded_id
                assert about.title == "About Time"
                assert about.release_date == date(2013, 6, 27)
                assert about.tmdb_poster_path == "/ls6zswrOZVhCXQBh96DlbnLBajM.jpg"
                assert about.tmdb_last_credits_hydration == stamp
                assert rows[1360882].tmdb_poster_path is None
                before = {tmdb_id: row.id for tmdb_id, row in rows.items()}
            await search.execute("About Time", GuestContext(uuid4(), "synthetic"))
            await writer.drain()
            async with movies_uows() as uow:
                assert {
                    row.tmdb_id: row.id
                    for row in (await uow.session.scalars(select(MovieRow))).all()
                } == before
    finally:
        await writer.close()
        await registry.close()
