from collections.abc import Sequence

from pgvector import Vector
from pgvector.psycopg.vector import register_vector_info
from psycopg import AsyncConnection
from psycopg.types import TypeInfo
from sqlalchemy import CursorResult, text
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.application.ports.embeddings import Embedding
from lumiere.application.ports.overview_embeddings import PendingOverview

# Timeline eligibility (a release date and either a followed person's credit
# or any guest's watchlist entry), a non-blank overview and no vector yet. The
# running total in id order keeps the first row and stops before the request's
# character budget is exceeded.
_PENDING = text("""
    SELECT id, overview
    FROM (
        SELECT
            movies.id,
            movies.overview,
            row_number() OVER (ORDER BY movies.id) AS position,
            sum(length(movies.overview)) OVER (ORDER BY movies.id) AS running_total
        FROM movies
        WHERE movies.embedding IS NULL
          AND movies.release_date IS NOT NULL
          AND movies.overview ~ '[^[:space:]]'
          AND (
              EXISTS (
                  SELECT 1
                  FROM credits
                  JOIN follows ON follows.person_id = credits.person_id
                  WHERE credits.movie_id = movies.id
              )
              OR EXISTS (SELECT 1 FROM watchlist WHERE watchlist.movie_id = movies.id)
          )
    ) AS eligible
    WHERE position = 1 OR running_total <= :budget
    ORDER BY id
    LIMIT :limit
""")

# One batched statement for the whole pass; an existing vector is never replaced.
# Vectors bind in pgvector's binary format (4 bytes a dimension), not as text.
_STORE = text(
    "UPDATE movies SET embedding = :embedding WHERE id = :id AND embedding IS NULL"
)


async def _register_vector(connection: AsyncConnection) -> None:
    if connection.adapters.types.get("vector") is None:
        info = await TypeInfo.fetch(connection, "vector")
        if info is None:
            raise LookupError("the vector extension is not installed")
        register_vector_info(connection, info)


class PostgresOverviewEmbeddingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def pending(self, limit: int, character_budget: int) -> list[PendingOverview]:
        rows = await self.session.execute(
            _PENDING, {"limit": limit, "budget": character_budget}
        )
        return [PendingOverview(row.id, row.overview) for row in rows]

    async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int:
        if not embeddings:
            return 0
        connection = await self.session.connection()
        raw = await connection.get_raw_connection()
        driver = raw.driver_connection
        assert isinstance(driver, AsyncConnection)
        await _register_vector(driver)
        result = await self.session.execute(
            _STORE,
            [
                {"id": movie_id, "embedding": Vector(list(values))}
                for movie_id, values in embeddings
            ],
        )
        assert isinstance(result, CursorResult)
        return result.rowcount
