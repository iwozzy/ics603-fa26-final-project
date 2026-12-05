from lumiere.application.ports.catalog import MovieCatalog
from lumiere.application.ports.movies import MoviesPersistenceQueue
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_search import MovieSearchCandidate, SearchMoviesResult
from lumiere.domain.search import normalize_movie_query


class SearchMovies:
    def __init__(
        self,
        catalog: MovieCatalog,
        gate: ProviderGate,
        movies_queue: MoviesPersistenceQueue,
    ) -> None:
        self.catalog = catalog
        self.gate = gate
        self.movies_queue = movies_queue

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMoviesResult:
        query = normalize_movie_query(raw_query)

        async def fetch() -> tuple[MovieSearchCandidate, ...]:
            try:
                return await self.catalog.search_first_page(query)
            except Exception:  # noqa: BLE001 — sanitize provider failures; cancellation propagates
                raise SearchFailed("provider") from None

        # The gate admits and charges at start; its own failures propagate unchanged.
        movies = await self.gate.run(context, fetch)
        selected = movies[:7]
        if selected:
            try:
                self.movies_queue.enqueue(selected)
            except Exception:  # noqa: BLE001, S110 — persistence never gates search
                pass
        return SearchMoviesResult(query, selected)
