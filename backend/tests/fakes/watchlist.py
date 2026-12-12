from dataclasses import replace
from datetime import date
from types import TracebackType
from typing import Self
from uuid import UUID

from lumiere.application.ports.watchlist import WatchlistRepository
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import (
    MovieIdentity,
    StoredMovie,
    WatchlistMovie,
    WatchlistTarget,
)


def sample_movie(provider_id: int) -> WatchlistMovie:
    return WatchlistMovie(
        CatalogProvider.TMDB,
        provider_id,
        f"Movie {provider_id}",
        date(2013, 1, 1),
        None,
        None,
        False,
        provider_id,
    )


class MemoryWatchlist:
    def __init__(self) -> None:
        self.profiles: set[UUID] = set()
        self.movies: dict[int, WatchlistMovie] = {}
        # Movie ids on the guest's timeline: only these can be saved by id.
        self.eligible: set[int] = set()
        self.memberships: dict[tuple[UUID, int], tuple[int, bool]] = {}
        self.operations: list[str] = []
        self.commits = 0
        self.rollbacks = 0
        self.commit_error: Exception | None = None
        self.sequence = 0

    def __call__(self) -> "MemoryWatchlistTransaction":
        return MemoryWatchlistTransaction(self)


class MemoryWatchlistTransaction:
    def __init__(self, store: MemoryWatchlist) -> None:
        self.store = store
        self.memberships = dict(store.memberships)
        self.watchlist: WatchlistRepository = self
        self.committed = False

    async def __aenter__(self) -> Self:
        self.store.operations.append("enter")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if not self.committed:
            await self.rollback()

    async def commit(self) -> None:
        self.store.operations.append("commit")
        if self.store.commit_error:
            raise self.store.commit_error
        self.store.memberships = dict(self.memberships)
        self.store.commits += 1
        self.committed = True

    async def rollback(self) -> None:
        self.store.operations.append("rollback")
        self.store.rollbacks += 1

    async def lock_profile(self, profile_id: UUID) -> bool:
        self.store.operations.append("lock_profile")
        return profile_id in self.store.profiles

    async def add(self, profile_id: UUID, target: WatchlistTarget, seen: bool) -> bool:
        self.store.operations.append("add")
        if isinstance(target, StoredMovie):
            on_timeline = target.id in self.store.eligible or any(
                owner == profile_id and movie_id == target.id
                for owner, movie_id in self.memberships
            )
            movie_id = (
                target.id if on_timeline and target.id in self.store.movies else None
            )
        else:
            movie_id = self.movie_id(target)
        if movie_id is None:
            return False
        existing = self.memberships.get((profile_id, movie_id))
        if existing is None:
            self.store.sequence += 1
            self.memberships[profile_id, movie_id] = (self.store.sequence, seen)
        else:
            self.memberships[profile_id, movie_id] = (existing[0], existing[1] or seen)
        return True

    def movie_id(self, target: WatchlistTarget) -> int | None:
        if isinstance(target, StoredMovie):
            return target.id if target.id in self.store.movies else None
        identity: MovieIdentity = target
        return next(
            (
                key
                for key, movie in self.store.movies.items()
                if (movie.provider, movie.provider_id)
                == (identity.provider, identity.provider_id)
            ),
            None,
        )

    async def remove(self, profile_id: UUID, target: WatchlistTarget) -> None:
        self.store.operations.append("remove")
        if (movie_id := self.movie_id(target)) is not None:
            self.memberships.pop((profile_id, movie_id), None)

    async def set_seen(
        self, profile_id: UUID, target: WatchlistTarget, seen: bool
    ) -> None:
        self.store.operations.append("set_seen")
        movie_id = self.movie_id(target)
        if (
            movie_id is not None
            and (existing := self.memberships.get((profile_id, movie_id))) is not None
        ):
            self.memberships[profile_id, movie_id] = (existing[0], seen)

    async def list_movies(self, profile_id: UUID) -> tuple[WatchlistMovie, ...]:
        self.store.operations.append("list_movies")
        owned = [
            (movie_id, seen)
            for (owner, movie_id), (_, seen) in self.memberships.items()
            if owner == profile_id
        ]
        # Mirrors the server order: release_date DESC NULLS FIRST, title ASC, movie_id DESC.
        owned.sort(key=lambda row: -row[0])
        owned.sort(key=lambda row: self.store.movies[row[0]].title)
        owned.sort(
            key=lambda row: self.store.movies[row[0]].release_date or date.max,
            reverse=True,
        )
        return tuple(
            replace(self.store.movies[movie_id], seen=seen, id=movie_id)
            for movie_id, seen in owned
        )
