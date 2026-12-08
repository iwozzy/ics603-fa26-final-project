from dataclasses import dataclass

from lumiere.domain.following import FollowingSnapshot
from lumiere.domain.watchlist import WatchlistSnapshot


@dataclass(frozen=True)
class ProfileSnapshot:
    following: FollowingSnapshot
    watchlist: WatchlistSnapshot
