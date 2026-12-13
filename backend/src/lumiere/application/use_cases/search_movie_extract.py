from functools import partial

from lumiere.application.ports.catalog import MovieCatalog
from lumiere.application.ports.clock import Clock
from lumiere.application.ports.extraction import MovieTitleExtractor
from lumiere.application.ports.movies import MoviesPersistenceQueue
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.application.ports.usage import UsageAdmission
from lumiere.application.title_validation import TitleValidator
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import (
    MAX_SEARCHED_TITLES,
    SearchMovieExtractResult,
    assemble_note_movies,
    clean_extracted_titles,
)
from lumiere.domain.movie_photo import MoviePhoto
from lumiere.domain.search import normalize_movie_query


class SearchMovieExtract:
    """Extract titles from a pasted note or a photo; validate the first few on TMDB."""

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
        self._validator = TitleValidator(
            catalog, gate, phase_timeout=title_phase_timeout
        )

    async def execute(
        self, source: str | MoviePhoto, context: GuestContext
    ) -> SearchMovieExtractResult:
        query: str | None
        if isinstance(source, MoviePhoto):
            query = None
            extract = partial(self.extractor.extract_titles_from_photo, source)
        else:
            query = normalize_movie_query(source)
            extract = partial(self.extractor.extract_titles, query)
        await self.admission.admit_and_charge(
            context, self.clock.now(), budget="llm_provider"
        )
        try:
            raw = await extract()
        except Exception:  # noqa: BLE001 — sanitize model failures; cancellation propagates
            raise SearchFailed("provider") from None
        titles = clean_extracted_titles(raw)
        pages = await self._validator.search(titles[:MAX_SEARCHED_TITLES], context)
        rows = assemble_note_movies(pages)
        complete = all(page is not None for page in pages)
        if rows:
            try:
                self.movies_queue.enqueue(rows)
            except Exception:  # noqa: BLE001, S110 — persistence never gates search
                pass
        return SearchMovieExtractResult(query, rows, titles, complete)
