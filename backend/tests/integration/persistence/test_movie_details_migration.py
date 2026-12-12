from collections.abc import Callable
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text

from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork

DETAIL_COLUMNS = {
    "tmdb_backdrop_path": ("text", True),
    "homepage": ("text", True),
    "imdb_id": ("text", True),
    "runtime": ("integer", True),
    "tagline": ("text", True),
}


def _detail_columns(connection: Connection) -> dict[str, tuple[str, bool]]:
    rows = connection.execute(
        text(
            """
            SELECT attname, format_type(atttypid, atttypmod), NOT attnotnull
            FROM pg_attribute
            WHERE attrelid = 'movies'::regclass
              AND attname = ANY(:names)
              AND NOT attisdropped
            """
        ),
        {"names": list(DETAIL_COLUMNS)},
    ).all()
    return {row[0]: (row[1], row[2]) for row in rows}


async def test_0014_adds_nullable_movie_detail_columns_and_downgrade_removes_them(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    revision = ScriptDirectory(
        str(Path(__file__).parents[3] / "migrations")
    ).get_revision("0014_movie_details")
    assert revision is not None
    assert revision.down_revision == "0013_movie_embeddings"

    def roundtrip(connection: Connection) -> None:
        assert _detail_columns(connection) == DETAIL_COLUMNS
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.downgrade()
            assert _detail_columns(connection) == {}
            revision.module.upgrade()
            assert _detail_columns(connection) == DETAIL_COLUMNS

    async with uows() as uow:
        await (await uow.session.connection()).run_sync(roundtrip)
