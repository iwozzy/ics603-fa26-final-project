from dataclasses import dataclass
from datetime import date

from lumiere.domain.people import CatalogProvider


@dataclass(frozen=True)
class MovieIdentity:
    provider: CatalogProvider
    provider_id: int


@dataclass(frozen=True)
class StoredMovie:
    """A movie addressed by its application id (movies.id)."""

    id: int


type WatchlistTarget = MovieIdentity | StoredMovie


@dataclass(frozen=True)
class WatchlistMovie:
    provider: CatalogProvider
    provider_id: int
    title: str
    release_date: date | None
    poster_image_url: str | None
    overview: str | None
    seen: bool
    id: int


@dataclass(frozen=True)
class WatchlistSnapshot:
    movies: tuple[WatchlistMovie, ...]
    limit: int
