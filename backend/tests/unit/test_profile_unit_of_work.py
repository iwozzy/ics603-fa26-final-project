import asyncio
from typing import Any, cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lumiere.adapters.outbound.persistence.profile_unit_of_work import (
    PostgresProfileUnitOfWork,
)
from lumiere.domain.errors import SearchFailed


class FailingSession:
    def __init__(self, error: BaseException) -> None:
        self.error = error
        self.calls: list[str] = []

    async def begin(self) -> None:
        self.calls.append("begin")

    async def execute(self, statement: Any) -> None:
        self.calls.append("execute")
        raise self.error

    def in_transaction(self) -> bool:
        return "rollback" not in self.calls

    async def rollback(self) -> None:
        self.calls.append("rollback")

    async def close(self) -> None:
        self.calls.append("close")

    async def invalidate(self) -> None:
        self.calls.append("invalidate")


def factory(session: FailingSession) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], lambda: session)


async def test_failed_isolation_statement_rolls_back_closes_and_reports_storage() -> (
    None
):
    session = FailingSession(
        OperationalError("SET TRANSACTION", {}, Exception("db down"))
    )
    with pytest.raises(SearchFailed, match="storage"):
        async with PostgresProfileUnitOfWork(factory(session)):
            pytest.fail("body must not run")
    assert session.calls == ["begin", "execute", "rollback", "close"]


async def test_cancelled_isolation_statement_invalidates_connection() -> None:
    session = FailingSession(asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        async with PostgresProfileUnitOfWork(factory(session)):
            pytest.fail("body must not run")
    assert session.calls == ["begin", "execute", "invalidate"]
