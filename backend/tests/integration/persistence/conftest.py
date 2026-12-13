import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from lumiere.adapters.outbound.persistence.filmography_unit_of_work import (
    PostgresFilmographyUnitOfWork,
)
from lumiere.adapters.outbound.persistence.following_unit_of_work import (
    PostgresFollowingUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movie_credits_unit_of_work import (
    PostgresMovieCreditsUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movie_details_unit_of_work import (
    PostgresMovieDetailsUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movies_unit_of_work import (
    PostgresMoviesUnitOfWork,
)
from lumiere.adapters.outbound.persistence.overview_embedding_unit_of_work import (
    PostgresOverviewEmbeddingUnitOfWork,
)
from lumiere.adapters.outbound.persistence.people_unit_of_work import (
    PostgresPeopleUnitOfWork,
)
from lumiere.adapters.outbound.persistence.profile_unit_of_work import (
    PostgresProfileUnitOfWork,
)
from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
    PostgresTimelineUnitOfWork,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.adapters.outbound.persistence.watchlist_unit_of_work import (
    PostgresWatchlistUnitOfWork,
)

TEST_DATABASE_URL = "postgresql+psycopg://lumiere_test@127.0.0.1:15432/lumiere_test"


def migrate(connection: Connection, target: str) -> None:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).parents[3] / "migrations")
    )
    config.attributes["connection"] = connection
    if target == "base":
        command.downgrade(config, target)
    else:
        command.upgrade(config, target)


@pytest.fixture
async def uows() -> AsyncIterator[Callable[[], PostgresAccessUnitOfWork]]:
    if os.environ.get("LUMIERE_RUN_PERSISTENCE") != "1":
        pytest.skip("isolated Postgres requires make test-integration")
    # Fixed disposable loopback URL: never consume operator connection settings.
    engine = create_async_engine(
        TEST_DATABASE_URL, pool_size=5, max_overflow=5, hide_parameters=True
    )
    async with engine.begin() as connection:
        await connection.run_sync(migrate, "head")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield lambda: PostgresAccessUnitOfWork(factory)
    async with engine.begin() as connection:
        # Migration 0011's downgrade deliberately fails while undated movies
        # exist; tests may leave some, so clear the catalog before tearing down.
        await connection.execute(
            text(
                "DO $$ BEGIN IF to_regclass('movies') IS NOT NULL THEN TRUNCATE credits, movies CASCADE; END IF; END $$"
            )
        )
        await connection.run_sync(migrate, "base")
    await engine.dispose()


@pytest.fixture
def people_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresPeopleUnitOfWork]:
    return lambda: PostgresPeopleUnitOfWork(uows().factory)


@pytest.fixture
def movies_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresMoviesUnitOfWork]:
    return lambda: PostgresMoviesUnitOfWork(uows().factory)


@pytest.fixture
def following_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresFollowingUnitOfWork]:
    return lambda: PostgresFollowingUnitOfWork(uows().factory)


@pytest.fixture
def filmography_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresFilmographyUnitOfWork]:
    return lambda: PostgresFilmographyUnitOfWork(uows().factory)


@pytest.fixture
def timeline_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresTimelineUnitOfWork]:
    return lambda: PostgresTimelineUnitOfWork(uows().factory)


@pytest.fixture
def movie_details_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresMovieDetailsUnitOfWork]:
    return lambda: PostgresMovieDetailsUnitOfWork(uows().factory)


@pytest.fixture
def watchlist_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresWatchlistUnitOfWork]:
    return lambda: PostgresWatchlistUnitOfWork(uows().factory)


@pytest.fixture
def profile_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresProfileUnitOfWork]:
    return lambda: PostgresProfileUnitOfWork(uows().factory)


@pytest.fixture
def overview_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresOverviewEmbeddingUnitOfWork]:
    return lambda: PostgresOverviewEmbeddingUnitOfWork(uows().factory)


@pytest.fixture
def movie_credits_uows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> Callable[[], PostgresMovieCreditsUnitOfWork]:
    return lambda: PostgresMovieCreditsUnitOfWork(uows().factory)
