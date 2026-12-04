from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from lumiere.domain.movie_note import SearchMovieNoteResult
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.search import MAX_MOVIE_QUERY_LENGTH

Nonblank = Annotated[str, Field(min_length=1, pattern=r"[^\s\uFEFF]")]

# Pasted-note searches return up to 20 titles; typed search's use case still caps at 7.
MAX_MOVIE_ROWS = 20


class MovieSearchCandidateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    # Null provider identity marks an unverified title extracted from a pasted note.
    provider: CatalogProvider | None
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)] | None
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


def note_response(result: SearchMovieNoteResult) -> SearchMoviesResponse:
    return SearchMoviesResponse(
        query=result.query,
        movies=[
            MovieSearchCandidateResponse(
                provider=None,
                provider_id=None,
                title=item.title,
                release_date=None,
                poster_image_url=None,
                overview=None,
            )
            for item in result.titles
        ],
    )
