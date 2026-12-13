"""Export with inert services; no settings, clients, or sessions are constructed."""

import json
from pathlib import Path
from typing import cast

from lumiere.adapters.inbound.http.deps import HttpServices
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
from lumiere.main import create_app


def export() -> None:
    services = HttpServices(
        cast(PeopleSearch, None),
        cast(GuestIdentities, None),
        b"",
        search_movies=cast(MoviesSearch, None),
        search_movie_extract=cast(MovieExtractSearch, None),
        list_following=cast(ListFollowingPort, None),
        follow_person=cast(FollowPersonPort, None),
        unfollow_person=cast(UnfollowPersonPort, None),
        list_timeline=cast(ListTimelinePort, None),
        save_movie=cast(SaveMoviePort, None),
        remove_movie=cast(RemoveMoviePort, None),
        set_movie_seen=cast(SetMovieSeenPort, None),
        get_profile=cast(GetProfilePort, None),
        get_movie_details=cast(GetMovieDetailsPort, None),
        suggest_movies=cast(SuggestMoviesPort, None),
    )
    document = create_app(services).openapi()
    path = Path(__file__).resolve().parents[2] / "openapi.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    export()
