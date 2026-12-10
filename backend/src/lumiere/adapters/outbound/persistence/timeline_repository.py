from datetime import date
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import TextClause

from lumiere.adapters.outbound.clients.tmdb_people.mapper import profile_path
from lumiere.domain.embeddings import EMBEDDING_DIMENSIONS
from lumiere.domain.timeline import (
    MovieSummary,
    TimelineMode,
    TimelineSelection,
    TimelineWindow,
)

# A dated movie credited to a followed person or on the guest's watchlist.
# One EXISTS over a UNION ALL, not two OR'd EXISTS: an OR makes the planner
# hash both subqueries, scanning all of credits on every request, while this
# keeps each branch a per-movie index probe.
_ELIGIBLE = """
    movies.release_date IS NOT NULL AND EXISTS (
        SELECT 1
        FROM credits
        JOIN follows ON follows.person_id = credits.person_id
        WHERE credits.movie_id = movies.id AND follows.profile_id = :profile_id
        UNION ALL
        SELECT 1
        FROM watchlist
        WHERE watchlist.movie_id = movies.id AND watchlist.profile_id = :profile_id
    )
"""
SIMILARITY_THRESHOLD = 0.25
# Cosine similarity >= threshold, compared as pgvector's own distance so a movie
# exactly on the threshold is not lost to a second float subtraction.
MAX_COSINE_DISTANCE = 1 - SIMILARITY_THRESHOLD
# Appended to every eligibility check, so the scans and the opposite probes
# both see only matching movies. No vector index: results are date ordered.
_MATCHES = f"""    AND movies.embedding IS NOT NULL
    AND (movies.embedding <=> :query_embedding) <= {MAX_COSINE_DISTANCE}
"""
_MOVIE_KEY = "(release_date, id)"
_POSITION = "(:position_date, :position_id)"
_TODAY = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"
_AS_OF = "(SELECT as_of FROM params)"


def _scan(predicate: str, eligible: str, *, newer: bool) -> str:
    order = "ASC" if newer else "DESC"
    return f"""
        SELECT id, title, overview, tmdb_poster_path, release_date, {newer} AS is_newer
        FROM movies
        WHERE {predicate} AND {eligible}
        ORDER BY release_date {order}, id {order}
        LIMIT :scan_limit
    """


def _available(predicate: str, eligible: str) -> str:
    return f"EXISTS (SELECT 1 FROM movies WHERE {predicate} AND {eligible})"


def _statement(mode: TimelineMode, *, filtered: bool = False) -> TextClause:
    eligible = _ELIGIBLE + _MATCHES if filtered else _ELIGIBLE
    as_of = _TODAY if mode in ("initial", "anchored") else "NULL::date"
    opposite_older = opposite_newer = "FALSE"

    # An opposite probe includes a surviving row cursor. Because each scan
    # starts at the closest eligible movie, there can be no skipped rows
    # between that edge and the cursor.
    match mode:
        case "initial":
            candidates = _scan(f"release_date <= {_AS_OF}", eligible, newer=False)
            opposite_newer = _available(f"release_date > {_AS_OF}", eligible)
        case "older":
            candidates = _scan(f"{_MOVIE_KEY} < {_POSITION}", eligible, newer=False)
            opposite_newer = _available(f"{_MOVIE_KEY} >= {_POSITION}", eligible)
        case "newer":
            candidates = _scan(f"{_MOVIE_KEY} > {_POSITION}", eligible, newer=True)
            opposite_older = _available(f"{_MOVIE_KEY} <= {_POSITION}", eligible)
        case "future_boundary":
            candidates = _scan("release_date > :boundary_date", eligible, newer=True)
            opposite_older = _available("release_date <= :boundary_date", eligible)
        case "anchored":
            older = _scan(f"{_MOVIE_KEY} <= {_POSITION}", eligible, newer=False)
            newer = _scan(f"{_MOVIE_KEY} > {_POSITION}", eligible, newer=True)
            candidates = f"({older}) UNION ALL ({newer})"

    return text(f"""
        WITH params AS (SELECT {as_of} AS as_of),
        candidates AS ({candidates}),
        metadata AS (
            SELECT as_of, {opposite_older} AS opposite_older, {opposite_newer} AS opposite_newer
            FROM params
        )
        SELECT candidates.*, metadata.*
        FROM metadata LEFT JOIN candidates ON TRUE
        ORDER BY candidates.release_date DESC, candidates.id DESC
    """)


_MODES: tuple[TimelineMode, ...] = (
    "initial",
    "older",
    "newer",
    "future_boundary",
    "anchored",
)
_STATEMENTS = {mode: _statement(mode) for mode in _MODES}


# Same modes with the similarity predicate; the unfiltered text is untouched.
_SEARCH_STATEMENTS = {
    mode: _statement(mode, filtered=True).bindparams(
        bindparam("query_embedding", type_=Vector(EMBEDDING_DIMENSIONS))
    )
    for mode in _MODES
}


class PostgresTimelineRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def read(
        self, profile_id: UUID, selection: TimelineSelection
    ) -> TimelineWindow:
        params: dict[str, UUID | date | int | list[float]] = {
            "profile_id": profile_id,
            "scan_limit": selection.limit + 1,
        }
        statements = _STATEMENTS
        if selection.query_embedding is not None:
            statements = _SEARCH_STATEMENTS
            params["query_embedding"] = list(selection.query_embedding)
        if selection.position is not None:
            params.update(
                position_date=selection.position.release_date,
                position_id=selection.position.id,
            )
        if selection.boundary_date is not None:
            params["boundary_date"] = selection.boundary_date

        rows = (await self.session.execute(statements[selection.mode], params)).all()
        older: list[MovieSummary] = []
        newer: list[MovieSummary] = []
        for row in rows:
            if row.id is not None:
                path = profile_path(row.tmdb_poster_path)
                movie = MovieSummary(
                    id=row.id,
                    title=row.title,
                    overview=row.overview,
                    release_date=row.release_date,
                    poster_image_url=f"https://image.tmdb.org/t/p/w500{path}"
                    if path
                    else None,
                )
                (newer if row.is_newer else older).append(movie)

        # The SQL output is descending. The extra row is at the top for the
        # ascending newer scan and at the bottom for the descending older scan.
        limit = selection.limit
        kept_newer = newer[-limit:]
        metadata = rows[0]
        return TimelineWindow(
            items=tuple(kept_newer + older[:limit]),
            has_older=metadata.opposite_older or len(older) > limit,
            has_newer=metadata.opposite_newer or len(newer) > limit,
            as_of=metadata.as_of,
            anchor_index=len(kept_newer)
            if selection.mode == "anchored" and older
            else None,
        )
