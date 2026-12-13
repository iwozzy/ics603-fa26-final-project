from lumiere.domain.access import GuestContext
from lumiere.domain.movie_suggestions import SuggestMoviesResult


class FakeMovieSuggester:
    def __init__(
        self, titles: tuple[str, ...] = (), *, error: Exception | None = None
    ) -> None:
        self.titles = titles
        self.error = error
        self.prompts: list[str] = []

    async def suggest_titles(self, prompt: str) -> tuple[str, ...]:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return self.titles


class FakeSuggestMovies:
    """A ``SuggestMoviesPort`` answering a fixed result or raising ``error``."""

    def __init__(self, result: SuggestMoviesResult | None = None) -> None:
        self.result = result or SuggestMoviesResult(())
        self.error: Exception | None = None
        self.contexts: list[GuestContext] = []

    async def execute(self, context: GuestContext) -> SuggestMoviesResult:
        self.contexts.append(context)
        if self.error is not None:
            raise self.error
        return self.result
