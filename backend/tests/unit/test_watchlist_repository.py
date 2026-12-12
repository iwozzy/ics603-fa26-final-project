from typing import Any, cast
from uuid import uuid4

from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.adapters.outbound.persistence.watchlist_repository import (
    PostgresWatchlistRepository,
)


class EmptyResult:
    def tuples(self) -> list[Any]:
        return []


class RecordingSession:
    def __init__(self) -> None:
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> EmptyResult:
        self.statements.append(statement)
        return EmptyResult()


async def test_list_movies_does_not_select_embedding() -> None:
    session = RecordingSession()
    await PostgresWatchlistRepository(cast(AsyncSession, session)).list_movies(uuid4())
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "movies.title" in sql
    assert "embedding" not in sql
