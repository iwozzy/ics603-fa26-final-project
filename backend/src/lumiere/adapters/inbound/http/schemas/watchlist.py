from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lumiere.adapters.inbound.http.schemas.movies import Nonblank
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.timeline import MAX_MOVIE_ID


class RemoveMovieRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]


class SaveMovieRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    seen: Annotated[bool, Field(strict=True)]


class RemoveMovieByIdRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]


class SaveMovieByIdRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]
    seen: Annotated[bool, Field(strict=True)]


class WatchlistMovieResponse(BaseModel):
    # Not derived from MovieSearchCandidateResponse: saved movies always carry
    # catalog identity, while pasted-note search rows may lack it.
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    title: Nonblank
    release_date: date | None
    poster_image_url: str | None
    overview: str | None
    seen: bool


class WatchlistResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    movies: Annotated[list[WatchlistMovieResponse], Field(max_length=100)]
    limit: Literal[100]
