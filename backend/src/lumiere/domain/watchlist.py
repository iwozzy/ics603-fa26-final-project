from dataclasses import dataclass

from lumiere.domain.people import CatalogProvider


@dataclass(frozen=True)
class MovieIdentity:
    provider: CatalogProvider
    provider_id: int


@dataclass(frozen=True)
class WatchlistMovie:
    provider: CatalogProvider
    provider_id: int
    title: str
    release_year: int | None
    poster_image_url: str | None
    overview: str | None
    seen: bool


@dataclass(frozen=True)
class WatchlistSnapshot:
    movies: tuple[WatchlistMovie, ...]
    limit: int
