from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from lumiere.domain.movie_credits import HydratedMovie

type CreditType = Literal["cast", "crew"]

PROFILE_IMAGE_BASE = "https://image.tmdb.org/t/p/w180_and_h180_face"


def profile_image_url(path: str | None) -> str | None:
    """Prefix a profile path the F012 mapper has already sanitised."""
    return PROFILE_IMAGE_BASE + path if path else None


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


@dataclass(frozen=True)
class StoredCredit:
    """A stored credit with what the merge orders by: credits.id and credits.tmdb_id."""

    credit: MovieCredit
    row_id: int
    provider_credit_id: str


def merge_credits(
    stored: Sequence[StoredCredit], fetched: HydratedMovie
) -> tuple[MovieCredit, ...]:
    """TMDB's kept credits plus stored ones it lacks, as the next read will hold them.

    Order matches the database read after the F012 write: credit type, then
    credit order nulls last, then stored credits by credits.id, then credits new
    to the database by TMDB credit id (the write inserts them in that order).
    """
    fetched_by_id = {c.provider_credit_id: c for c in fetched.credits}
    people = {p.provider_id: p for p in fetched.people}
    known_ids = {s.credit.provider_id: s.credit.id for s in stored}
    keyed: list[tuple[tuple[str, bool, int, int, int | str], MovieCredit]] = []

    def person_fields(provider_id: int, credit: MovieCredit) -> MovieCredit:
        person = people.get(provider_id)
        if person is None:
            return credit
        return replace(
            credit,
            name=person.name,
            profile_image_url=profile_image_url(person.profile_path),
        )

    for item in stored:
        credit = item.credit
        update = fetched_by_id.get(item.provider_credit_id)
        if update is not None:
            credit = replace(
                credit,
                credit_type=update.credit_type,
                credit_character=update.character,
                credit_order=update.order,
                credit_department=update.department,
                credit_job=update.job,
            )
        credit = person_fields(credit.provider_id, credit)
        order = credit.credit_order
        key = (credit.credit_type, order is None, order or 0, 0, item.row_id)
        keyed.append((key, credit))

    stored_ids = {s.provider_credit_id for s in stored}
    for new in fetched.credits:
        if new.provider_credit_id in stored_ids:
            continue
        credit = MovieCredit(
            id=known_ids.get(new.person_provider_id),
            provider="tmdb",
            provider_id=new.person_provider_id,
            name="",
            profile_image_url=None,
            credit_type=new.credit_type,
            credit_character=new.character,
            credit_order=new.order,
            credit_department=new.department,
            credit_job=new.job,
        )
        credit = person_fields(new.person_provider_id, credit)
        key = (
            new.credit_type,
            new.order is None,
            new.order or 0,
            1,
            new.provider_credit_id,
        )
        keyed.append((key, credit))

    keyed.sort(key=lambda pair: pair[0])
    return tuple(credit for _, credit in keyed)
