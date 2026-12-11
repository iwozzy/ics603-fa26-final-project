from dataclasses import dataclass
from enum import StrEnum

from lumiere.domain.search import normalize_query  # noqa: F401 — compatibility re-export

MAX_PROVIDER_ID = 2**53 - 1


class CatalogProvider(StrEnum):
    TMDB = "tmdb"


@dataclass(frozen=True)
class PersonSummary:
    provider: CatalogProvider
    provider_id: int
    name: str
    known_for_department: str | None
    profile_image_url: str | None
    known_for: tuple[str, ...]
    provider_profile_path: str | None = None
    id: int | None = None


@dataclass(frozen=True)
class SearchPeopleResult:
    query: str
    people: tuple[PersonSummary, ...]
