from lumiere.application.ports.clock import Clock
from lumiere.application.ports.extraction import MovieTitleExtractor
from lumiere.application.ports.usage import UsageAdmission
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import SearchMovieNoteResult, clean_extracted_titles
from lumiere.domain.search import normalize_movie_query


class SearchMovieNote:
    """Extract movie titles from a pasted note. Results are never persisted."""

    def __init__(
        self, extractor: MovieTitleExtractor, admission: UsageAdmission, clock: Clock
    ) -> None:
        self.extractor = extractor
        self.admission = admission
        self.clock = clock

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMovieNoteResult:
        query = normalize_movie_query(raw_query)
        await self.admission.admit_and_charge(
            context, self.clock.now(), budget="llm_provider"
        )
        try:
            raw = await self.extractor.extract_titles(query)
        except Exception:  # noqa: BLE001 — sanitize model failures; cancellation propagates
            raise SearchFailed("provider") from None
        return SearchMovieNoteResult(query, clean_extracted_titles(raw))
