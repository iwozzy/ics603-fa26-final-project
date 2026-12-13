from lumiere.application.ports.clock import Clock
from lumiere.application.ports.movies import MoviesPersistenceQueue
from lumiere.application.ports.profile import ProfileUnitOfWorkFactory
from lumiere.application.ports.suggestion import MovieSuggester
from lumiere.application.ports.usage import UsageAdmission
from lumiere.application.title_validation import TitleValidator
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import assemble_note_movies, clean_extracted_titles
from lumiere.domain.movie_suggestions import (
    MAX_SUGGESTED_TITLES,
    SuggestMoviesResult,
    preferences_from,
)


class SuggestMovies:
    """Suggest movies from the guest's follows and watchlist; validate them on TMDB."""

    def __init__(
        self,
        profiles: ProfileUnitOfWorkFactory,
        suggester: MovieSuggester,
        admission: UsageAdmission,
        clock: Clock,
        validator: TitleValidator,
        movies_queue: MoviesPersistenceQueue,
    ) -> None:
        self.profiles = profiles
        self.suggester = suggester
        self.admission = admission
        self.clock = clock
        self.validator = validator
        self.movies_queue = movies_queue

    async def execute(self, context: GuestContext) -> SuggestMoviesResult:
        # Read before charging: a failed read costs the guest nothing.
        async with self.profiles() as uow:
            people = await uow.follows.list_people(context.profile_id)
            movies = await uow.watchlist.list_movies(context.profile_id)
        prompt = preferences_from(people, movies).to_prompt()
        await self.admission.admit_and_charge(
            context, self.clock.now(), budget="llm_provider"
        )
        try:
            raw = await self.suggester.suggest_titles(prompt)
        except Exception:  # noqa: BLE001 — sanitize model failures; cancellation propagates
            raise SearchFailed("provider") from None
        titles = clean_extracted_titles(raw)[:MAX_SUGGESTED_TITLES]
        pages = await self.validator.search(titles, context)
        rows = assemble_note_movies(pages)
        if rows:
            try:
                self.movies_queue.enqueue(rows)
            except Exception:  # noqa: BLE001, S110 — persistence never gates suggestions
                pass
        return SuggestMoviesResult(
            rows,
            suggested_count=len(titles),
            dropped_count=sum(page is None for page in pages),
            missed_count=sum(page == () for page in pages),
        )
