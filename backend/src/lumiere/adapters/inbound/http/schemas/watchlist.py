from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lumiere.adapters.inbound.http.schemas.movies import MovieSearchCandidateResponse
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider


class RemoveMovieRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]


class SaveMovieRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    seen: Annotated[bool, Field(strict=True)]


class WatchlistMovieResponse(MovieSearchCandidateResponse):
    seen: bool


class WatchlistResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    movies: Annotated[list[WatchlistMovieResponse], Field(max_length=10)]
    limit: Literal[10]
