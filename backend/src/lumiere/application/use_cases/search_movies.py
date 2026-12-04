from lumiere.application.ports.catalog import MovieCatalog
from lumiere.application.ports.clock import Clock
from lumiere.application.ports.movies import MoviesPersistenceQueue
from lumiere.application.ports.usage import UsageAdmission
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.search import normalize_movie_query


class SearchMovies:
    def __init__(
        self,
        catalog: MovieCatalog,
        admission: UsageAdmission,
        clock: Clock,
        movies_queue: MoviesPersistenceQueue,
    ) -> None:
        self.catalog = catalog
        self.admission = admission
        self.clock = clock
        self.movies_queue = movies_queue

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMoviesResult:
        query = normalize_movie_query(raw_query)
        await self.admission.admit_and_charge(context, self.clock.now())
        try:
            movies = await self.catalog.search_first_page(query)
        except Exception:  # noqa: BLE001 — sanitize provider failures; cancellation propagates
            raise SearchFailed("provider") from None
        selected = movies[:7]
        if selected:
            try:
                self.movies_queue.enqueue(selected)
            except Exception:  # noqa: BLE001, S110 — persistence never gates search
                pass
        return SearchMoviesResult(query, selected)
