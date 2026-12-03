from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import Boolean, Connection, DateTime, inspect, text
from sqlalchemy.exc import IntegrityError

from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork


async def test_watchlist_migration_constraints_and_roundtrip(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    revision = ScriptDirectory(
        str(Path(__file__).parents[3] / "migrations")
    ).get_revision("0012_watchlist")
    assert revision is not None
    assert revision.down_revision == "0011_nullable_movie_release_date"

    def roundtrip(connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.downgrade()
            assert not inspect(connection).has_table("watchlist")
            guest = uuid4()
            connection.execute(
                text("INSERT INTO guest_profiles VALUES (:id)"), {"id": guest}
            )
            movie = connection.scalar(
                text(
                    "INSERT INTO movies(tmdb_id,title) VALUES (1,'About Time') RETURNING id"
                )
            )
            person = connection.scalar(
                text(
                    "INSERT INTO people(tmdb_id,name,known_for) VALUES (1,'Tom','[]') RETURNING id"
                )
            )
            connection.execute(
                text("INSERT INTO follows(profile_id,person_id) VALUES (:g,:p)"),
                {"g": guest, "p": person},
            )
            revision.module.upgrade()
            schema = inspect(connection)
            assert schema.get_pk_constraint("watchlist")["constrained_columns"] == [
                "profile_id",
                "movie_id",
            ]
            assert {
                fk["referred_table"] for fk in schema.get_foreign_keys("watchlist")
            } == {"movies", "guest_profiles"}
            columns = {c["name"]: c for c in schema.get_columns("watchlist")}
            assert set(columns) == {"profile_id", "movie_id", "saved_at", "seen"}
            assert all(not c["nullable"] for c in columns.values())
            stamp_type = columns["saved_at"]["type"]
            assert isinstance(stamp_type, DateTime) and stamp_type.timezone
            assert "clock_timestamp()" in str(columns["saved_at"]["default"])
            assert isinstance(columns["seen"]["type"], Boolean)
            assert str(columns["seen"]["default"]) == "false"
            args = {"guest": guest, "movie": movie}
            statement = text(
                "INSERT INTO watchlist(profile_id,movie_id) VALUES (:guest,:movie)"
            )
            connection.execute(statement, args)
            assert connection.scalar(text("SELECT seen FROM watchlist")) is False
            for invalid in (
                args,
                {"guest": uuid4(), "movie": movie},
                {"guest": guest, "movie": -1},
            ):
                try:
                    with connection.begin_nested():
                        connection.execute(statement, invalid)
                except IntegrityError:
                    pass
                else:
                    raise AssertionError("invalid watchlist row accepted")
            revision.module.downgrade()
            assert not inspect(connection).has_table("watchlist")
            assert connection.scalar(text("SELECT id FROM movies")) == movie
            assert connection.scalar(text("SELECT count(*) FROM follows")) == 1
            revision.module.upgrade()

    async with uows() as uow:
        await (await uow.session.connection()).run_sync(roundtrip)
