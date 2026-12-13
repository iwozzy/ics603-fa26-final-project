from typing import Protocol

from lumiere.domain.access import GuestContext
from lumiere.domain.movie_suggestions import SuggestMoviesResult


class MovieSuggester(Protocol):
    async def suggest_titles(self, prompt: str) -> tuple[str, ...]: ...


class SuggestMoviesPort(Protocol):
    async def execute(self, context: GuestContext) -> SuggestMoviesResult: ...
