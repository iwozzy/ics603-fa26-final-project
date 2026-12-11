from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from lumiere.domain.access import GuestContext
from lumiere.domain.watchlist import WatchlistMovie, WatchlistSnapshot, WatchlistTarget


class WatchlistRepository(Protocol):
    async def lock_profile(self, profile_id: UUID) -> bool: ...
    async def add(self, profile_id: UUID, target: WatchlistTarget, seen: bool) -> bool:
        """Ensure membership, never clearing seen; return whether the local movie exists, including on repeats.

        A StoredMovie target must also be on the guest's timeline, or nothing is saved and it returns False.
        """
        ...

    async def list_movies(self, profile_id: UUID) -> tuple[WatchlistMovie, ...]: ...
    async def remove(self, profile_id: UUID, target: WatchlistTarget) -> None:
        """Delete the membership if present; absent profile, movie, or row is a no-op."""
        ...

    async def set_seen(
        self, profile_id: UUID, target: WatchlistTarget, seen: bool
    ) -> None:
        """Set seen on an existing membership only; never inserts and never moves saved_at."""
        ...


class WatchlistUnitOfWork(Protocol):
    watchlist: WatchlistRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


class WatchlistUnitOfWorkFactory(Protocol):
    def __call__(self) -> WatchlistUnitOfWork: ...


class SaveMoviePort(Protocol):
    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> WatchlistSnapshot: ...


class RemoveMoviePort(Protocol):
    async def execute(self, target: WatchlistTarget, context: GuestContext) -> None: ...


class SetMovieSeenPort(Protocol):
    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> None: ...
