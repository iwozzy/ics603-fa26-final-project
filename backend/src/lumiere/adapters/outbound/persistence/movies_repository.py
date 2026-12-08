from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.adapters.outbound.persistence.models import MovieRow
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider


class PostgresMoviesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert_batch(self, movies: tuple[MovieSearchCandidate, ...]) -> None:
        if not movies:
            return
        unique: dict[int, MovieSearchCandidate] = {}
        for movie in movies:
            if movie.provider != CatalogProvider.TMDB:
                raise ValueError("unsupported provider")
            unique.setdefault(movie.provider_id, movie)
        # Sorted keys keep row-lock order consistent with the filmography writer.
        statement = insert(MovieRow).values(
            [
                {
                    "tmdb_id": m.provider_id,
                    "title": m.title,
                    "overview": m.overview,
                    "tmdb_poster_path": m.provider_poster_path,
                    "release_date": m.release_date,
                }
                for _, m in sorted(unique.items())
            ]
        )
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[MovieRow.tmdb_id],
                set_={
                    field: getattr(statement.excluded, field)
                    for field in (
                        "title",
                        "overview",
                        "tmdb_poster_path",
                        "release_date",
                    )
                },
            )
        )
