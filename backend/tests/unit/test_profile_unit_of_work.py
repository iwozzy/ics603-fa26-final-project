import asyncio
from typing import Any, cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lumiere.adapters.outbound.persistence.profile_unit_of_work import (
    PostgresProfileUnitOfWork,
)
from lumiere.domain.errors import SearchFailed


class RecordingSession:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.options: dict[str, Any] | None = None

    async def begin(self) -> None:
        self.calls.append("begin")

    async def connection(
        self, execution_options: dict[str, Any] | None = None
    ) -> None:
        self.calls.append("connection")
        self.options = execution_options

    async def execute(self, statement: Any) -> None:
        self.calls.append("execute")

    def in_transaction(self) -> bool:
        return "rollback" not in self.calls

    async def rollback(self) -> None:
        self.calls.append("rollback")

    async def close(self) -> None:
        self.calls.append("close")

    async def invalidate(self) -> None:
        self.calls.append("invalidate")


class FailingSession(RecordingSession):
    def __init__(self, error: BaseException) -> None:
        super().__init__()
        self.error = error

    async def connection(
        self, execution_options: dict[str, Any] | None = None
    ) -> None:
        await super().connection(execution_options)
        raise self.error


def factory(session: RecordingSession) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], lambda: session)


async def test_failed_connection_rolls_back_closes_and_reports_storage() -> None:
    session = FailingSession(
        OperationalError("BEGIN", {}, Exception("db down"))
    )
    with pytest.raises(SearchFailed, match="storage"):
        async with PostgresProfileUnitOfWork(factory(session)):
            pytest.fail("body must not run")
    assert session.calls == ["begin", "connection", "rollback", "close"]


async def test_cancelled_connection_invalidates_connection() -> None:
    session = FailingSession(asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        async with PostgresProfileUnitOfWork(factory(session)):
            pytest.fail("body must not run")
    assert session.calls == ["begin", "connection", "invalidate"]


async def test_opens_connection_with_snapshot_options_and_runs_no_statement() -> None:
    session = RecordingSession()
    async with PostgresProfileUnitOfWork(factory(session)):
        pass
    assert session.options == {
        "isolation_level": "REPEATABLE READ",
        "postgresql_readonly": True,
    }
    assert "execute" not in session.calls
