from typing import Protocol

from lumiere.domain.access import GuestContext
from lumiere.domain.movie_note import SearchMovieExtractResult
from lumiere.domain.movie_photo import MoviePhoto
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


class MovieExtractSearch(Protocol):
    async def execute(
        self, source: str | MoviePhoto, context: GuestContext
    ) -> SearchMovieExtractResult: ...
