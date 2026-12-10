from collections.abc import Sequence

from pgvector import Vector
from sqlalchemy import CursorResult, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import BigInteger, Text

from lumiere.application.ports.embeddings import Embedding
from lumiere.application.ports.overview_embeddings import PendingOverview

# Timeline eligibility (a followed person's credit and a release date), a
# non-blank overview and no vector yet. The running total in id order keeps
# the first row and stops before the request's character budget is exceeded.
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
          AND EXISTS (
              SELECT 1
              FROM credits
              JOIN follows ON follows.person_id = credits.person_id
              WHERE credits.movie_id = movies.id
          )
    ) AS eligible
    WHERE position = 1 OR running_total <= :budget
    ORDER BY id
    LIMIT :limit
""")

# One statement for the whole pass; an existing vector is never replaced.
_STORE = text("""
    UPDATE movies
    SET embedding = pending.embedding::vector
    FROM unnest(:ids, :embeddings) AS pending(id, embedding)
    WHERE movies.id = pending.id AND movies.embedding IS NULL
""").bindparams(
    bindparam("ids", type_=ARRAY(BigInteger)),
    bindparam("embeddings", type_=ARRAY(Text)),
)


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
        result = await self.session.execute(
            _STORE,
            {
                "ids": [movie_id for movie_id, _ in embeddings],
                "embeddings": [
                    Vector(list(values)).to_text() for _, values in embeddings
                ],
            },
        )
        assert isinstance(result, CursorResult)
        return result.rowcount
