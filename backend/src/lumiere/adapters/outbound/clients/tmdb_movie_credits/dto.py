from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from lumiere.domain.people import MAX_PROVIDER_ID

type Nonblank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
type PersonId = Annotated[int, Field(gt=0, le=MAX_PROVIDER_ID)]


class CastDTO(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    id: PersonId
    credit_id: Nonblank
    name: object = None
    profile_path: object = None
    character: object = None
    order: object = None


class CrewDTO(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    id: PersonId
    credit_id: Nonblank
    name: object = None
    profile_path: object = None
    department: object = None
    job: object = None


class CreditsDTO(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    cast: list[CastDTO]
    crew: list[CrewDTO]


class MovieDetailsDTO(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    id: Annotated[int, Field(gt=0, le=2**63 - 1)]
    title: Nonblank
    overview: object = None
    poster_path: object = None
    backdrop_path: object = None
    release_date: object = None
    homepage: object = None
    imdb_id: object = None
    runtime: object = None
    tagline: object = None
    credits: CreditsDTO
