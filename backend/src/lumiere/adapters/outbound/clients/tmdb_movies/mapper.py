import re
from datetime import date

from lumiere.adapters.outbound.clients.tmdb_movies.dto import MovieDTO
from lumiere.adapters.outbound.clients.tmdb_people.mapper import nonblank, profile_path
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider


def release_date(value: object) -> date | None:
    raw = nonblank(value)
    if raw is None:
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == raw else None


def poster_image_url(path: str | None) -> str | None:
    return "https://image.tmdb.org/t/p/w92" + path if path else None


def map_movie(movie: MovieDTO) -> MovieSearchCandidate | None:
    # Include the BOM whitespace recognized by browser string validation.
    title = nonblank(re.sub(r"^[\s\uFEFF]+|[\s\uFEFF]+$", "", movie.title))
    if title is None:
        return None
    released = release_date(movie.release_date)
    path = profile_path(movie.poster_path)
    return MovieSearchCandidate(
        CatalogProvider.TMDB,
        movie.id,
        title,
        released.year if released else None,
        poster_image_url(path),
        nonblank(movie.overview),
        released,
        path,
    )
