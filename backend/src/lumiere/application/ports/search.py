from typing import Protocol

from lumiere.domain.access import GuestContext
from lumiere.domain.movie_note import SearchMovieNoteResult
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.people import SearchPeopleResult


class PeopleSearch(Protocol):
    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchPeopleResult: ...


class MoviesSearch(Protocol):
    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMoviesResult: ...


class MovieNoteSearch(Protocol):
    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMovieNoteResult: ...
