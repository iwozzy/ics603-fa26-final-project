from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from lumiere.domain.access import GuestContext
from lumiere.domain.watchlist import MovieIdentity, WatchlistMovie, WatchlistSnapshot


class WatchlistRepository(Protocol):
    async def lock_profile(self, profile_id: UUID) -> bool: ...
    async def add(self, profile_id: UUID, identity: MovieIdentity, seen: bool) -> bool:
        """Ensure membership, never clearing seen; return whether the local movie exists, including on repeats."""
        ...
    async def list_movies(self, profile_id: UUID) -> tuple[WatchlistMovie, ...]: ...


class WatchlistUnitOfWork(Protocol):
    watchlist: WatchlistRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, exc_type: type[BaseException] | None,
                        exc: BaseException | None, tb: TracebackType | None) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


class WatchlistUnitOfWorkFactory(Protocol):
    def __call__(self) -> WatchlistUnitOfWork: ...


class SaveMoviePort(Protocol):
    async def execute(self, identity: MovieIdentity, seen: bool, context: GuestContext) -> WatchlistSnapshot: ...
