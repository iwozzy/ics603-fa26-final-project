from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from lumiere.domain.movie_note import MAX_NOTE_TITLES, SearchMovieExtractResult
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
    query: Annotated[str, Field(min_length=1, max_length=MAX_MOVIE_QUERY_LENGTH)]
    movies: Annotated[
        list[MovieSearchCandidateResponse], Field(max_length=MAX_MOVIE_ROWS)
    ]
    # Present on pasted-note searches (even when empty), absent on typed searches.
    extracted_titles: (
        Annotated[list[Nonblank], Field(max_length=MAX_NOTE_TITLES)] | None
    ) = None


def note_response(result: SearchMovieExtractResult) -> SearchMoviesResponse:
    if result.query is None:  # Interim until the photo route maps a query-less result.
        raise TypeError("photo results have no query")
    return SearchMoviesResponse(
        query=result.query,
        movies=[
            MovieSearchCandidateResponse.model_validate(movie)
            for movie in result.movies
        ],
        extracted_titles=list(result.extracted_titles),
    )
