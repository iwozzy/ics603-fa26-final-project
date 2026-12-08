from typing import Protocol

from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import PersonSummary


class PeopleCatalog(Protocol):
    async def search_first_page(self, query: str) -> tuple[PersonSummary, ...]: ...


class MovieCatalog(Protocol):
    async def search_first_page(
        self, query: str
    ) -> tuple[MovieSearchCandidate, ...]: ...
