import json
from collections.abc import Sequence
from dataclasses import dataclass

from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import PersonSummary
from lumiere.domain.watchlist import WatchlistMovie

MAX_SUGGESTED_TITLES = 3


@dataclass(frozen=True)
class MoviePreferences:
    """What the suggestion agent sees: names and titles from the guest's profile."""

    following: tuple[str, ...]
    watchlist: tuple[str, ...]  # saved, not seen
    seen: tuple[str, ...]

    def to_prompt(self) -> str:
        # Keep in step with the eval's ``MoviePreferences.model_dump_json()``
        # (backend/evals/movie_suggestions.py): same keys, order, compact
        # separators and unescaped non-ASCII.
        return json.dumps(
            {
                "following": list(self.following),
                "watchlist": list(self.watchlist),
                "seen": list(self.seen),
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )


def preferences_from(
    people: Sequence[PersonSummary], movies: Sequence[WatchlistMovie]
) -> MoviePreferences:
    return MoviePreferences(
        tuple(person.name for person in people),
        tuple(movie.title for movie in movies if not movie.seen),
        tuple(movie.title for movie in movies if movie.seen),
    )


@dataclass(frozen=True)
class SuggestMoviesResult:
    movies: tuple[MovieSearchCandidate, ...]
    # Diagnostics for the boundary span; the HTTP response carries only movies.
    suggested_count: int = 0  # non-blank titles from the model, at most 3
    # Searches that never answered: gate refusal (quota, 429 cooldown past the
    # phase deadline, shutdown), a timeout or a provider error.
    dropped_count: int = 0
    missed_count: int = 0  # searches the catalog answered with no match
