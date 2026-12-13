from collections.abc import Callable

from lumiere.application.ports.watchlist import WatchlistUnitOfWorkFactory
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import WatchlistFailed
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.timeline import valid_movie_id
from lumiere.domain.watchlist import (
    MovieIdentity,
    StoredMovie,
    WatchlistSnapshot,
    WatchlistTarget,
)

GUEST_WATCHLIST_LIMIT = 100


def valid_identity(identity: MovieIdentity) -> bool:
    return (
        identity.provider == CatalogProvider.TMDB
        and type(identity.provider_id) is int
        and 1 <= identity.provider_id <= MAX_PROVIDER_ID
    )


def valid_target(target: WatchlistTarget) -> bool:
    if isinstance(target, StoredMovie):
        return valid_movie_id(target.id)
    return valid_identity(target)


class SaveMovie:
    def __init__(
        self,
        factory: WatchlistUnitOfWorkFactory,
        *,
        on_committed: Callable[[], None] | None = None,
    ) -> None:
        self.factory = factory
        # A saved movie joins the guest's timeline: a listener here can embed it.
        self._on_committed = on_committed

    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> WatchlistSnapshot:
        if not valid_target(target) or type(seen) is not bool:
            raise WatchlistFailed("invalid_identity")
        async with self.factory() as uow:
            if not await uow.watchlist.lock_profile(context.profile_id):
                raise WatchlistFailed("session")
            if not await uow.watchlist.add(context.profile_id, target, seen):
                raise WatchlistFailed("missing_movie")
            snapshot = WatchlistSnapshot(
                await uow.watchlist.list_movies(context.profile_id),
                GUEST_WATCHLIST_LIMIT,
            )
            if len(snapshot.movies) > GUEST_WATCHLIST_LIMIT:
                raise WatchlistFailed("watchlist_limit")
            await uow.commit()
        self._committed()
        return snapshot

    def _committed(self) -> None:
        if self._on_committed is not None:
            try:
                self._on_committed()
            except Exception:  # noqa: BLE001, S110 — saving is independent of its listeners
                pass


class RemoveMovie:
    def __init__(self, factory: WatchlistUnitOfWorkFactory) -> None:
        self.factory = factory

    async def execute(self, target: WatchlistTarget, context: GuestContext) -> None:
        if not valid_target(target):
            raise WatchlistFailed("invalid_identity")
        # Removal cannot exceed the cap, so no profile lock: one idempotent statement.
        async with self.factory() as uow:
            await uow.watchlist.remove(context.profile_id, target)
            await uow.commit()


class SetMovieSeen:
    def __init__(self, factory: WatchlistUnitOfWorkFactory) -> None:
        self.factory = factory

    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> None:
        if not valid_target(target) or type(seen) is not bool:
            raise WatchlistFailed("invalid_identity")
        # Never inserts, so no profile lock: one idempotent statement.
        async with self.factory() as uow:
            await uow.watchlist.set_seen(context.profile_id, target, seen)
            await uow.commit()
