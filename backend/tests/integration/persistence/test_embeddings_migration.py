from collections.abc import Callable
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text

from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork


def _embedding_column(connection: Connection) -> tuple[str, bool] | None:
    row = connection.execute(
        text(
            """
            SELECT format_type(atttypid, atttypmod), NOT attnotnull
            FROM pg_attribute
            WHERE attrelid = 'movies'::regclass
              AND attname = 'embedding'
              AND NOT attisdropped
            """
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1])


def _has_vector_extension(connection: Connection) -> bool:
    return bool(
        connection.scalar(
            text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")
        )
    )


async def test_0013_adds_nullable_vector_column_and_downgrade_keeps_extension(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    revision = ScriptDirectory(
        str(Path(__file__).parents[3] / "migrations")
    ).get_revision("0013_movie_embeddings")
    assert revision is not None
    assert revision.down_revision == "0012_watchlist"

    def roundtrip(connection: Connection) -> None:
        assert _has_vector_extension(connection)
        assert _embedding_column(connection) == ("vector(1536)", True)
        indexes = connection.scalars(
            text("SELECT indexdef FROM pg_indexes WHERE tablename = 'movies'")
        ).all()
        assert indexes
        assert not [index for index in indexes if "embedding" in index]
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.downgrade()
            assert _embedding_column(connection) is None
            assert _has_vector_extension(connection)
            revision.module.upgrade()
            assert _embedding_column(connection) == ("vector(1536)", True)

    async with uows() as uow:
        await (await uow.session.connection()).run_sync(roundtrip)
