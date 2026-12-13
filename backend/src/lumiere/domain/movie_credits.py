from dataclasses import dataclass
from datetime import date
from typing import Literal

MAX_CAST = 14
CREW_JOBS: frozenset[str] = frozenset(
    job.lower()
    for job in (
        "Director",
        "Co-Director",
        "Director of Photography",
        "Still Photographer",
        "Colorist",
        "Editor",
        "Costume Designer",
        "Costume Design",
        "Art Direction",
        "Set Designer",
        "Storyboard Artist",
        "Graphic Designer",
        "Original Music Composer",
        "Original Film Writer",
        "Original Story",
        "Screenplay",
        "Writer",
        "Software Engineer",
        "Supervising Animator",
        "Master Lighting Artist",
        "Music Director",
        "Story Artist",
        "Lead Character Designer",
        "Animation Department Coordinator",
        "Producer",
    )
)


@dataclass(frozen=True)
class HydratedMovieDetails:
    provider_id: int
    title: str
    overview: str | None
    poster_path: str | None
    backdrop_path: str | None
    release_date: date | None
    homepage: str | None
    imdb_id: str | None
    runtime: int | None
    tagline: str | None


@dataclass(frozen=True)
class CreditPerson:
    provider_id: int
    name: str
    profile_path: str | None


@dataclass(frozen=True)
class HydratedCredit:
    provider_credit_id: str
    person_provider_id: int
    credit_type: Literal["cast", "crew"]
    character: str | None
    department: str | None
    job: str | None
    order: int | None


@dataclass(frozen=True)
class HydratedMovie:
    details: HydratedMovieDetails
    people: tuple[CreditPerson, ...]
    credits: tuple[HydratedCredit, ...]
