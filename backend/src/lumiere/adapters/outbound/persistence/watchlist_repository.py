from uuid import UUID

from sqlalchemy import delete, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from lumiere.adapters.outbound.clients.tmdb_movies.mapper import poster_image_url
from lumiere.adapters.outbound.persistence.models import (
    GuestProfileRow,
    MovieRow,
    WatchlistRow,
)
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import MovieIdentity, WatchlistMovie


class PostgresWatchlistRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock_profile(self, profile_id: UUID) -> bool:
        return (
            await self.session.scalar(
                select(GuestProfileRow.id)
                .where(GuestProfileRow.id == profile_id)
                .with_for_update()
            )
            is not None
        )

    async def add(self, profile_id: UUID, identity: MovieIdentity, seen: bool) -> bool:
        movie = (
            select(MovieRow.id)
            .where(MovieRow.tmdb_id == identity.provider_id)
            .cte("movie")
        )
        statement = insert(WatchlistRow).from_select(
            ["profile_id", "movie_id", "seen"],
            select(literal(profile_id), movie.c.id, literal(seen)),
        )
        # Seen is sticky and saved_at never moves on conflict.
        upserted = statement.on_conflict_do_update(
            index_elements=[WatchlistRow.profile_id, WatchlistRow.movie_id],
            set_={"seen": WatchlistRow.seen | statement.excluded.seen},
        ).cte("upserted")
        # Select the candidate, not INSERT RETURNING: repeats still have a movie.
        return (
            await self.session.scalar(select(movie.c.id).add_cte(upserted)) is not None
        )

    async def remove(self, profile_id: UUID, identity: MovieIdentity) -> None:
        await self.session.execute(
            delete(WatchlistRow)
            .where(
                WatchlistRow.profile_id == profile_id,
                WatchlistRow.movie_id == MovieRow.id,
                MovieRow.tmdb_id == identity.provider_id,
            )
            .execution_options(synchronize_session=False)
        )

    async def set_seen(
        self, profile_id: UUID, identity: MovieIdentity, seen: bool
    ) -> None:
        # UPDATE only: never inserts, and saved_at is left untouched.
        await self.session.execute(
            update(WatchlistRow)
            .where(
                WatchlistRow.profile_id == profile_id,
                WatchlistRow.movie_id == MovieRow.id,
                MovieRow.tmdb_id == identity.provider_id,
            )
            .values(seen=seen)
            .execution_options(synchronize_session=False)
        )

    async def list_movies(self, profile_id: UUID) -> tuple[WatchlistMovie, ...]:
        rows = await self.session.execute(
            select(MovieRow, WatchlistRow.seen)
            .join(WatchlistRow, WatchlistRow.movie_id == MovieRow.id)
            .where(WatchlistRow.profile_id == profile_id)
            .order_by(
                MovieRow.release_date.desc().nulls_first(),
                MovieRow.title.asc(),
                WatchlistRow.movie_id.desc(),
            )
        )
        return tuple(
            WatchlistMovie(
                provider=CatalogProvider.TMDB,
                provider_id=row.tmdb_id,
                title=row.title,
                release_date=row.release_date,
                poster_image_url=poster_image_url(row.tmdb_poster_path),
                overview=row.overview,
                seen=seen,
                id=row.id,
            )
            for row, seen in rows.tuples()
        )
