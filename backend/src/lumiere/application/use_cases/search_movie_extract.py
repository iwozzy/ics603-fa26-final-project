import asyncio

from lumiere.application.ports.catalog import MovieCatalog
from lumiere.application.ports.clock import Clock
from lumiere.application.ports.extraction import MovieTitleExtractor
from lumiere.application.ports.movies import MoviesPersistenceQueue
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.application.ports.usage import UsageAdmission
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import (
    MAX_SEARCHED_TITLES,
    SearchMovieExtractResult,
    assemble_note_movies,
    clean_extracted_titles,
)
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.search import normalize_movie_query

type Page = tuple[MovieSearchCandidate, ...]


class SearchMovieExtract:
    """Extract titles from a pasted note and validate the first few against TMDB."""

    def __init__(
        self,
        extractor: MovieTitleExtractor,
        admission: UsageAdmission,
        clock: Clock,
        catalog: MovieCatalog,
        gate: ProviderGate,
        movies_queue: MoviesPersistenceQueue,
        *,
        title_phase_timeout: float = 10,
    ) -> None:
        self.extractor = extractor
        self.admission = admission
        self.clock = clock
        self.catalog = catalog
        self.gate = gate
        self.movies_queue = movies_queue
        self.title_phase_timeout = title_phase_timeout

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMovieExtractResult:
        query = normalize_movie_query(raw_query)
        await self.admission.admit_and_charge(
            context, self.clock.now(), budget="llm_provider"
        )
        try:
            raw = await self.extractor.extract_titles(query)
        except Exception:  # noqa: BLE001 — sanitize model failures; cancellation propagates
            raise SearchFailed("provider") from None
        titles = clean_extracted_titles(raw)
        pages = await self._search_titles(titles[:MAX_SEARCHED_TITLES], context)
        rows = assemble_note_movies(pages)
        complete = all(page is not None for page in pages)
        if rows:
            try:
                self.movies_queue.enqueue(rows)
            except Exception:  # noqa: BLE001, S110 — persistence never gates search
                pass
        return SearchMovieExtractResult(query, rows, titles, complete)

    async def _search_titles(
        self, titles: tuple[str, ...], context: GuestContext
    ) -> list[Page | None]:
        """Search concurrently; a title that fails or is still pending drops out.

        ``None`` marks a transient drop-out; a deterministic miss is an empty page.
        """
        tasks = [asyncio.create_task(self._search(t, context)) for t in titles]
        done: set[asyncio.Task[Page | None]] = set()
        try:
            if tasks:
                done, _ = await asyncio.wait(tasks, timeout=self.title_phase_timeout)
        finally:
            # Request cancellation and the phase deadline both end every search.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return [
            task.result()
            if task in done and not task.cancelled() and task.exception() is None
            else None
            for task in tasks
        ]

    async def _search(self, title: str, context: GuestContext) -> Page | None:
        try:
            query = normalize_movie_query(title)
        except SearchFailed:
            return ()  # Invalid on every retry: a miss, not a transient drop-out.

        async def fetch() -> Page:
            return await self.catalog.search_first_page(query)

        try:
            return await self.gate.run(context, fetch)
        except ProviderGateClosed:
            # Shutdown refusal is not request cancellation: only this title drops out.
            return None
        except Exception:  # noqa: BLE001 — quota, provider, or throttle: the title drops out
            return None
