from collections.abc import Sequence

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.application.ports.movie_credits import PendingMovie
from lumiere.domain.movie_credits import CreditPerson, HydratedCredit, HydratedMovie

# Undated movies need no credits. Excluding them lets the order match a
# forward scan of ix_movies_release_date_id, so no sort is needed.
_PENDING = text("""
    SELECT id, tmdb_id FROM movies
    WHERE release_date IS NOT NULL
      AND (tmdb_last_credits_hydration IS NULL
           OR tmdb_last_credits_hydration < now() - make_interval(days => :days))
    ORDER BY release_date DESC, id DESC
    LIMIT :limit
""")

# One statement per batch. Every CTE sees the same snapshot, so the credits
# insert joins the RETURNING sets, not the tables. stamped_movies is never
# referenced; Postgres runs data-modifying CTEs regardless. Keys are sorted so
# concurrent writers take row locks in one order.
_WRITE = text("""
    WITH upserted_people AS (
        INSERT INTO people (tmdb_id, name, tmdb_profile_path)
        SELECT p.tmdb_id, p.name, p.tmdb_profile_path
        FROM jsonb_to_recordset(:people) AS p (
            tmdb_id bigint, name text, tmdb_profile_path text
        )
        ORDER BY p.tmdb_id
        ON CONFLICT (tmdb_id) DO UPDATE SET
            name = EXCLUDED.name,
            tmdb_profile_path = EXCLUDED.tmdb_profile_path
        RETURNING id, tmdb_id
    ), upserted_movies AS (
        INSERT INTO movies (
            tmdb_id, title, overview, tmdb_poster_path, tmdb_backdrop_path, release_date,
            homepage, imdb_id, runtime, tagline, tmdb_last_credits_hydration
        )
        SELECT m.tmdb_id, m.title, m.overview, m.tmdb_poster_path, m.tmdb_backdrop_path,
               m.release_date, m.homepage, m.imdb_id, m.runtime, m.tagline, now()
        FROM jsonb_to_recordset(:movies) AS m (
            tmdb_id bigint, stamp_only boolean, title text, overview text,
            tmdb_poster_path text, tmdb_backdrop_path text, release_date date,
            homepage text, imdb_id text, runtime integer, tagline text
        )
        WHERE NOT m.stamp_only
        ORDER BY m.tmdb_id
        ON CONFLICT (tmdb_id) DO UPDATE SET
            title = EXCLUDED.title,
            overview = EXCLUDED.overview,
            tmdb_poster_path = EXCLUDED.tmdb_poster_path,
            tmdb_backdrop_path = EXCLUDED.tmdb_backdrop_path,
            release_date = EXCLUDED.release_date,
            homepage = EXCLUDED.homepage,
            imdb_id = EXCLUDED.imdb_id,
            runtime = EXCLUDED.runtime,
            tagline = EXCLUDED.tagline,
            tmdb_last_credits_hydration = EXCLUDED.tmdb_last_credits_hydration
        RETURNING id, tmdb_id
    ), stamped_movies AS (
        UPDATE movies SET tmdb_last_credits_hydration = now()
        FROM jsonb_to_recordset(:movies) AS m (tmdb_id bigint, stamp_only boolean)
        WHERE m.stamp_only AND movies.tmdb_id = m.tmdb_id
        RETURNING movies.id
    )
    INSERT INTO credits (
        tmdb_id, movie_id, person_id, credit_type, credit_character, credit_order,
        credit_department, credit_job
    )
    SELECT c.tmdb_id, um.id, up.id, c.credit_type, c.credit_character, c.credit_order,
           c.credit_department, c.credit_job
    FROM jsonb_to_recordset(:credits) AS c (
        tmdb_id text, movie_tmdb_id bigint, person_tmdb_id bigint, credit_type text,
        credit_character text, credit_order integer, credit_department text, credit_job text
    )
    JOIN upserted_movies um ON um.tmdb_id = c.movie_tmdb_id
    JOIN upserted_people up ON up.tmdb_id = c.person_tmdb_id
    ORDER BY c.tmdb_id
    ON CONFLICT (tmdb_id) DO UPDATE SET
        movie_id = EXCLUDED.movie_id,
        person_id = EXCLUDED.person_id,
        credit_type = EXCLUDED.credit_type,
        credit_character = EXCLUDED.credit_character,
        credit_order = EXCLUDED.credit_order,
        credit_department = EXCLUDED.credit_department,
        credit_job = EXCLUDED.credit_job
""").bindparams(
    bindparam("people", type_=JSONB),
    bindparam("movies", type_=JSONB),
    bindparam("credits", type_=JSONB),
)


class PostgresMovieCreditsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def pending(self, limit: int, refresh_after_days: int) -> list[PendingMovie]:
        rows = await self.session.execute(
            _PENDING, {"limit": limit, "days": refresh_after_days}
        )
        return [PendingMovie(movie_id, tmdb_id) for movie_id, tmdb_id in rows]

    async def write(
        self, hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
    ) -> None:
        # ON CONFLICT DO UPDATE cannot touch one row twice in a statement.
        people: dict[int, CreditPerson] = {}
        credits: dict[str, tuple[int, HydratedCredit]] = {}
        movies: list[dict[str, object]] = []
        for movie in hydrated:
            details = movie.details
            for person in movie.people:
                people.setdefault(person.provider_id, person)
            for credit in movie.credits:
                credits.setdefault(
                    credit.provider_credit_id, (details.provider_id, credit)
                )
            movies.append(
                {
                    "tmdb_id": details.provider_id,
                    "stamp_only": False,
                    "title": details.title,
                    "overview": details.overview,
                    "tmdb_poster_path": details.poster_path,
                    "tmdb_backdrop_path": details.backdrop_path,
                    "release_date": details.release_date.isoformat()
                    if details.release_date
                    else None,
                    "homepage": details.homepage,
                    "imdb_id": details.imdb_id,
                    "runtime": details.runtime,
                    "tagline": details.tagline,
                }
            )
        movies.extend(
            {"tmdb_id": tmdb_id, "stamp_only": True} for tmdb_id in stamp_only
        )

        await self.session.execute(
            _WRITE,
            {
                "people": [
                    {
                        "tmdb_id": person.provider_id,
                        "name": person.name,
                        "tmdb_profile_path": person.profile_path,
                    }
                    for person in people.values()
                ],
                "movies": movies,
                "credits": [
                    {
                        "tmdb_id": credit.provider_credit_id,
                        "movie_tmdb_id": movie_tmdb_id,
                        "person_tmdb_id": credit.person_provider_id,
                        "credit_type": credit.credit_type,
                        "credit_character": credit.character,
                        "credit_order": credit.order,
                        "credit_department": credit.department,
                        "credit_job": credit.job,
                    }
                    for movie_tmdb_id, credit in credits.values()
                ],
            },
        )
