import re
from datetime import date

from lumiere.adapters.outbound.clients.tmdb_movies.dto import MovieDTO
from lumiere.adapters.outbound.clients.tmdb_people.mapper import nonblank, profile_path
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider


def release_year(value: object) -> int | None:
    raw = nonblank(value)
    if raw is None:
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    return parsed.year if parsed.isoformat() == raw else None


def map_movie(movie: MovieDTO) -> MovieSearchCandidate | None:
    # Include the BOM whitespace recognized by browser string validation.
    title = nonblank(re.sub(r"^[\s\uFEFF]+|[\s\uFEFF]+$", "", movie.title))
    if title is None:
        return None
    path = profile_path(movie.poster_path)
    return MovieSearchCandidate(
        CatalogProvider.TMDB, movie.id, title, release_year(movie.release_date),
        "https://image.tmdb.org/t/p/w92" + path if path else None,
        nonblank(movie.overview),
    )
