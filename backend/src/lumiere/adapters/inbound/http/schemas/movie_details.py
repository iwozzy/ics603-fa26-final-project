from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lumiere.domain.movie_details import MovieDetails
from lumiere.domain.people import MAX_PROVIDER_ID, CatalogProvider
from lumiere.domain.timeline import MAX_MOVIE_ID


class MovieCreditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    # Our people.id when the person is stored, else null.
    id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)] | None
    provider: CatalogProvider
    provider_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    name: str
    profile_image_url: str | None
    credit_type: Literal["cast", "crew"]
    credit_character: str | None
    credit_order: int | None
    credit_department: str | None
    credit_job: str | None


class MovieDetailsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, ge=1, le=MAX_MOVIE_ID)]
    title: str
    overview: str | None
    poster_image_url: str | None
    release_date: date
    # Present only when requested with include=credits.
    credits: list[MovieCreditResponse] | None = None

    @classmethod
    def from_details(cls, details: MovieDetails) -> "MovieDetailsResponse":
        response = cls(
            id=details.id,
            title=details.title,
            overview=details.overview,
            poster_image_url=details.poster_image_url,
            release_date=details.release_date,
        )
        if details.credits is not None:
            # Assigned, not passed as None, so exclude_unset keeps it only when asked.
            response.credits = [
                MovieCreditResponse.model_validate(credit) for credit in details.credits
            ]
        return response
