from dataclasses import dataclass

from lumiere.domain.people import CatalogProvider


@dataclass(frozen=True)
class MovieSearchCandidate:
    provider: CatalogProvider
    provider_id: int
    title: str
    release_year: int | None
    poster_image_url: str | None
    overview: str | None


@dataclass(frozen=True)
class SearchMoviesResult:
    query: str
    movies: tuple[MovieSearchCandidate, ...]
