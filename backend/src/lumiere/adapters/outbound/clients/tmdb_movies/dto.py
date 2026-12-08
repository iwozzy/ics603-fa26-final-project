from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from lumiere.domain.people import MAX_PROVIDER_ID


class Envelope(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)
    results: list[object]


class MovieDTO(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, gt=0, le=MAX_PROVIDER_ID)]
    title: StrictStr
    release_date: object = None
    poster_path: object = None
    overview: object = None
