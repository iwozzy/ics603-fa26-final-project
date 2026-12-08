from dataclasses import dataclass
from datetime import date

from lumiere.domain.people import CatalogProvider


@dataclass(frozen=True)
class MovieSearchCandidate:
    provider: CatalogProvider
    provider_id: int
    title: str
    release_year: int | None
    poster_image_url: str | None
    overview: str | None
    # release_date is returned over HTTP; release_year and provider_poster_path are internal.
    release_date: date | None = None
    provider_poster_path: str | None = None


@dataclass(frozen=True)
class SearchMoviesResult:
    query: str
    movies: tuple[MovieSearchCandidate, ...]
