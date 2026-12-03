from types import TracebackType
from typing import Self

from lumiere.application.ports.following import FollowingRepository
from lumiere.application.ports.watchlist import WatchlistRepository
from tests.fakes.following import MemoryFollowing
from tests.fakes.watchlist import MemoryWatchlist


class MemoryProfile:
    """Profile unit-of-work factory reading the committed state of both fakes."""

    def __init__(self, following: MemoryFollowing, watchlist: MemoryWatchlist) -> None:
        self.following = following
        self.watchlist = watchlist
        self.opened = 0
        self.error: Exception | None = None

    def __call__(self) -> "MemoryProfileTransaction":
        self.opened += 1
        return MemoryProfileTransaction(self)


class MemoryProfileTransaction:
    def __init__(self, store: MemoryProfile) -> None:
        self.store = store
        self.follows: FollowingRepository = store.following()
        self.watchlist: WatchlistRepository = store.watchlist()

    async def __aenter__(self) -> Self:
        if self.store.error:
            raise self.store.error
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None
