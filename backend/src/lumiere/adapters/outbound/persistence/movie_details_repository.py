from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.adapters.outbound.clients.tmdb_people.mapper import (
    image_url,
    profile_path,
)
from lumiere.adapters.outbound.persistence.eligibility import TIMELINE_ELIGIBLE
from lumiere.application.ports.movie_details import StoredMovie
from lumiere.domain.movie_details import (
    CreditType,
    MovieCredit,
    MovieDetails,
    StoredCredit,
)

_MOVIE_COLUMNS = """
    movies.id, movies.tmdb_id, movies.title, movies.overview,
    movies.tmdb_poster_path, movies.release_date, movies.tmdb_last_credits_hydration
"""

# Visible only when the movie is on this guest's timeline.
_MOVIE = text(f"""
    SELECT {_MOVIE_COLUMNS}
    FROM movies
    WHERE movies.id = :movie_id AND {TIMELINE_ELIGIBLE}
""")

# The movie and its credits in one round trip: one row per credit, or one row
# with null credit columns when none are stored. Cast in billing order, crew in
# stable stored order.
_MOVIE_WITH_CREDITS = text(f"""
    WITH movie AS (
        SELECT {_MOVIE_COLUMNS}
        FROM movies
        WHERE movies.id = :movie_id AND {TIMELINE_ELIGIBLE}
    )
    SELECT
        movie.*,
        stored.credit_row_id,
        stored.credit_tmdb_id,
        stored.person_id,
        stored.person_tmdb_id,
        stored.name,
        stored.tmdb_profile_path,
        stored.credit_type,
        stored.credit_character,
        stored.credit_order,
        stored.credit_department,
        stored.credit_job
    FROM movie
    LEFT JOIN (
        SELECT
            credits.movie_id,
            credits.id AS credit_row_id,
            credits.tmdb_id AS credit_tmdb_id,
            people.id AS person_id,
            people.tmdb_id AS person_tmdb_id,
            people.name,
            people.tmdb_profile_path,
            credits.credit_type,
            credits.credit_character,
            credits.credit_order,
            credits.credit_department,
            credits.credit_job
        FROM credits
        JOIN people ON people.id = credits.person_id
    ) AS stored ON stored.movie_id = movie.id
    ORDER BY
        stored.credit_type ASC,
        stored.credit_order ASC NULLS LAST,
        stored.credit_row_id ASC
""")


def _credit_type(value: str) -> CreditType:
    return "cast" if value == "cast" else "crew"


def _stored_credit(row: Row[Any]) -> StoredCredit:
    return StoredCredit(
        MovieCredit(
            id=row.person_id,
            provider="tmdb",
            provider_id=row.person_tmdb_id,
            name=row.name,
            profile_image_url=image_url(row.tmdb_profile_path),
            credit_type=_credit_type(row.credit_type),
            credit_character=row.credit_character,
            credit_order=row.credit_order,
            credit_department=row.credit_department,
            credit_job=row.credit_job,
        ),
        row_id=row.credit_row_id,
        provider_credit_id=row.credit_tmdb_id,
    )


class PostgresMovieDetailsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def read(
        self, profile_id: UUID, movie_id: int, *, with_credits: bool
    ) -> StoredMovie | None:
        params = {"movie_id": movie_id, "profile_id": profile_id}
        if not with_credits:
            movie = (await self.session.execute(_MOVIE, params)).one_or_none()
            return None if movie is None else _stored_movie(movie, None)
        rows = (await self.session.execute(_MOVIE_WITH_CREDITS, params)).all()
        if not rows:
            return None
        credits = tuple(
            _stored_credit(row) for row in rows if row.credit_row_id is not None
        )
        return _stored_movie(rows[0], credits)


def _stored_movie(
    movie: Row[Any], credits: Sequence[StoredCredit] | None
) -> StoredMovie:
    path = profile_path(movie.tmdb_poster_path)
    return StoredMovie(
        details=MovieDetails(
            id=movie.id,
            title=movie.title,
            overview=movie.overview,
            poster_image_url=f"https://image.tmdb.org/t/p/w500{path}" if path else None,
            release_date=movie.release_date,
            credits=None,
        ),
        provider_id=movie.tmdb_id,
        credits_hydrated_at=movie.tmdb_last_credits_hydration,
        credits=None if credits is None else tuple(credits),
    )
