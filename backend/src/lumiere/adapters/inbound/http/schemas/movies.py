from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider

Nonblank = Annotated[str, Field(min_length=1, pattern=r"[^\s\uFEFF]")]


class MovieSearchCandidateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    title: Nonblank
    release_year: Annotated[int, Field(strict=True, ge=1, le=9999)] | None
    poster_image_url: str | None
    overview: str | None


class SearchMoviesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    query: Annotated[str, Field(min_length=1, max_length=200)]
    movies: Annotated[list[MovieSearchCandidateResponse], Field(max_length=7)]
