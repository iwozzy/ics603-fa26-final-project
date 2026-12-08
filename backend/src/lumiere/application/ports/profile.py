from types import TracebackType
from typing import Protocol, Self

from lumiere.application.ports.following import FollowingRepository
from lumiere.application.ports.watchlist import WatchlistRepository
from lumiere.domain.access import GuestContext
from lumiere.domain.profile import ProfileSnapshot


class ProfileUnitOfWork(Protocol):
    follows: FollowingRepository
    watchlist: WatchlistRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...


class ProfileUnitOfWorkFactory(Protocol):
    def __call__(self) -> ProfileUnitOfWork: ...


class GetProfilePort(Protocol):
    async def execute(self, context: GuestContext) -> ProfileSnapshot: ...
