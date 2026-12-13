from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.adapters.outbound.clients.tmdb_people.mapper import (
    image_url,
    profile_path,
)
from lumiere.adapters.outbound.persistence.eligibility import TIMELINE_ELIGIBLE
from lumiere.domain.movie_details import CreditType, MovieCredit, MovieDetails

# Visible only when the movie is on this guest's timeline.
_MOVIE = text(f"""
    SELECT id, title, overview, tmdb_poster_path, release_date
    FROM movies
    WHERE movies.id = :movie_id AND {TIMELINE_ELIGIBLE}
""")

# Cast in billing order, crew in stable stored order.
_CREDITS = text("""
    SELECT
        people.id,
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
    WHERE credits.movie_id = :movie_id
    ORDER BY credits.credit_type ASC, credits.credit_order ASC NULLS LAST, credits.id ASC
""")


def _credit_type(value: str) -> CreditType:
    return "cast" if value == "cast" else "crew"


class PostgresMovieDetailsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def read(
        self, profile_id: UUID, movie_id: int, *, with_credits: bool
    ) -> MovieDetails | None:
        movie = (
            await self.session.execute(
                _MOVIE, {"movie_id": movie_id, "profile_id": profile_id}
            )
        ).one_or_none()
        if movie is None:
            return None
        credits: tuple[MovieCredit, ...] | None = None
        if with_credits:
            rows = await self.session.execute(_CREDITS, {"movie_id": movie_id})
            credits = tuple(
                MovieCredit(
                    id=row.id,
                    provider="tmdb",
                    provider_id=row.person_tmdb_id,
                    name=row.name,
                    profile_image_url=image_url(row.tmdb_profile_path),
                    credit_type=_credit_type(row.credit_type),
                    credit_character=row.credit_character,
                    credit_order=row.credit_order,
                    credit_department=row.credit_department,
                    credit_job=row.credit_job,
                )
                for row in rows
            )
        path = profile_path(movie.tmdb_poster_path)
        return MovieDetails(
            id=movie.id,
            title=movie.title,
            overview=movie.overview,
            poster_image_url=f"https://image.tmdb.org/t/p/w500{path}" if path else None,
            release_date=movie.release_date,
            credits=credits,
        )
