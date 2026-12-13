from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from lumiere.application.ports.following import (
    FollowPersonPort,
    ListFollowingPort,
    UnfollowPersonPort,
)
from lumiere.application.ports.guests import GuestIdentities
from lumiere.application.ports.movie_details import GetMovieDetailsPort
from lumiere.application.ports.profile import GetProfilePort
from lumiere.application.ports.search import (
    MovieExtractSearch,
    MoviesSearch,
    PeopleSearch,
)
from lumiere.application.ports.suggestion import SuggestMoviesPort
from lumiere.application.ports.timeline import ListTimelinePort
from lumiere.application.ports.watchlist import (
    RemoveMoviePort,
    SaveMoviePort,
    SetMovieSeenPort,
)


@dataclass(frozen=True)
class HttpServices:
    search_people: PeopleSearch
    guests: GuestIdentities
    ip_hash_key: bytes
    search_movies: MoviesSearch = field(kw_only=True)
    search_movie_extract: MovieExtractSearch = field(kw_only=True)
    list_following: ListFollowingPort = field(kw_only=True)
    follow_person: FollowPersonPort = field(kw_only=True)
    unfollow_person: UnfollowPersonPort = field(kw_only=True)
    list_timeline: ListTimelinePort = field(kw_only=True)
    save_movie: SaveMoviePort = field(kw_only=True)
    remove_movie: RemoveMoviePort = field(kw_only=True)
    set_movie_seen: SetMovieSeenPort = field(kw_only=True)
    get_profile: GetProfilePort = field(kw_only=True)
    get_movie_details: GetMovieDetailsPort = field(kw_only=True)
    suggest_movies: SuggestMoviesPort = field(kw_only=True)
    trusted_proxy_cidrs: tuple[str, ...] = ()
    ready: Callable[[], Awaitable[None]] | None = None
    search_cache_max_age_seconds: int = 300
