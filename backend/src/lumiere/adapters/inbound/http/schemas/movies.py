from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from lumiere.domain.movie_note import MAX_NOTE_TITLES, SearchMovieExtractResult
from lumiere.domain.movie_suggestions import MAX_SUGGESTED_TITLES, SuggestMoviesResult
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.search import MAX_MOVIE_QUERY_LENGTH

Nonblank = Annotated[str, Field(min_length=1, pattern=r"[^\s\uFEFF]")]

MAX_MOVIE_ROWS = 7


class MovieSearchCandidateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    title: Nonblank
    release_date: date | None
    poster_image_url: str | None
    overview: str | None


class SearchMoviesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    # Present on typed and pasted-note searches, absent on photo searches.
    query: (
        Annotated[str, Field(min_length=1, max_length=MAX_MOVIE_QUERY_LENGTH)] | None
    ) = None
    movies: Annotated[
        list[MovieSearchCandidateResponse], Field(max_length=MAX_MOVIE_ROWS)
    ]
    # Present on pasted-note searches (even when empty), absent on typed searches.
    extracted_titles: (
        Annotated[list[Nonblank], Field(max_length=MAX_NOTE_TITLES)] | None
    ) = None


def note_response(result: SearchMovieExtractResult) -> SearchMoviesResponse:
    movies = [
        MovieSearchCandidateResponse.model_validate(movie) for movie in result.movies
    ]
    titles = list(result.extracted_titles)
    if result.query is None:
        # Leaving query unset omits it under response_model_exclude_unset.
        return SearchMoviesResponse(movies=movies, extracted_titles=titles)
    return SearchMoviesResponse(
        query=result.query, movies=movies, extracted_titles=titles
    )


class SuggestMoviesResponse(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    movies: Annotated[
        list[MovieSearchCandidateResponse], Field(max_length=MAX_SUGGESTED_TITLES)
    ]

    @classmethod
    def from_result(cls, result: SuggestMoviesResult) -> "SuggestMoviesResponse":
        return cls(
            movies=[
                MovieSearchCandidateResponse.model_validate(movie)
                for movie in result.movies
            ]
        )
