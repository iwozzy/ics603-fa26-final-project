from dataclasses import dataclass
from datetime import date
from typing import Literal

type CreditType = Literal["cast", "crew"]


@dataclass(frozen=True)
class MovieCredit:
    # Our people.id when the person is stored, else None.
    id: int | None
    provider: Literal["tmdb"]
    provider_id: int
    name: str
    profile_image_url: str | None
    credit_type: CreditType
    credit_character: str | None
    credit_order: int | None
    credit_department: str | None
    credit_job: str | None


@dataclass(frozen=True)
class MovieDetails:
    id: int
    title: str
    overview: str | None
    poster_image_url: str | None
    release_date: date
    # None when credits were not requested; an empty tuple when none are stored.
    credits: tuple[MovieCredit, ...] | None
