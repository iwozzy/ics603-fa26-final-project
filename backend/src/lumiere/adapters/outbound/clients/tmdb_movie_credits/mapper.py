from datetime import date
from typing import Literal

from lumiere.adapters.outbound.clients.tmdb_movie_credits.dto import (
    CastDTO,
    CrewDTO,
    MovieDetailsDTO,
)
from lumiere.adapters.outbound.clients.tmdb_people.mapper import nonblank, profile_path
from lumiere.domain.errors import HydrationFailed
from lumiere.domain.movie_credits import (
    CREW_JOBS,
    MAX_CAST,
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)

_MAX_INTEGER = 2**31 - 1


def _text(value: object) -> str | None:
    # Postgres rejects NUL inside JSONB, so it never reaches the write.
    return nonblank(value.replace("\x00", "")) if isinstance(value, str) else None


def _integer(value: object, minimum: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if minimum <= value <= _MAX_INTEGER else None


def _path(value: object) -> str | None:
    return profile_path(_text(value))


def _release_date(value: object) -> date | None:
    raw = _text(value)
    if raw is None:
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == raw else None


def _credit(
    item: CastDTO | CrewDTO, credit_type: Literal["cast", "crew"]
) -> HydratedCredit:
    if isinstance(item, CastDTO):
        return HydratedCredit(
            item.credit_id,
            item.id,
            credit_type,
            _text(item.character),
            None,
            None,
            _integer(item.order, 0),
        )
    return HydratedCredit(
        item.credit_id,
        item.id,
        credit_type,
        None,
        _text(item.department),
        _text(item.job),
        None,
    )


def map_movie_credits(dto: MovieDetailsDTO, provider_id: int) -> HydratedMovie:
    if dto.id != provider_id:
        raise HydrationFailed("provider_identity_mismatch")
    title = _text(dto.title)
    if title is None:
        raise HydrationFailed("provider_response")

    # Conflicts are checked across every credit, kept or not, as in filmography.
    seen: dict[str, tuple[HydratedCredit, CreditPerson | None]] = {}
    cast: list[tuple[HydratedCredit, CreditPerson | None]] = []
    crew: list[tuple[HydratedCredit, CreditPerson | None]] = []
    groups: tuple[
        tuple[Literal["cast", "crew"], list[CastDTO] | list[CrewDTO]], ...
    ] = (
        ("cast", dto.credits.cast),
        ("crew", dto.credits.crew),
    )
    for credit_type, group in groups:
        for item in group:
            if "\x00" in item.credit_id:
                # Stripping it would change the credit's identity; JSONB rejects it.
                raise HydrationFailed("provider_response")
            name = _text(item.name)
            person = (
                None
                if name is None
                else CreditPerson(item.id, name, _path(item.profile_path))
            )
            entry = (_credit(item, credit_type), person)
            previous = seen.setdefault(item.credit_id, entry)
            if previous != entry:
                raise HydrationFailed("provider_credit_conflict")
            if previous is not entry:
                continue
            (cast if credit_type == "cast" else crew).append(entry)

    ranked = sorted(
        enumerate(cast),
        key=lambda pair: (pair[1][0].order is None, pair[1][0].order or 0, pair[0]),
    )
    kept_cast = [entry for _, entry in ranked[:MAX_CAST]]
    kept_crew = [
        entry
        for entry in crew
        if entry[0].job is not None and entry[0].job.lower() in CREW_JOBS
    ]

    people: dict[int, CreditPerson] = {}
    credits: list[HydratedCredit] = []
    for credit, person in (*kept_cast, *kept_crew):
        if person is None:
            continue  # The people table forbids blank names.
        people.setdefault(person.provider_id, person)
        credits.append(credit)

    details = HydratedMovieDetails(
        provider_id=dto.id,
        title=title,
        overview=_text(dto.overview),
        poster_path=_path(dto.poster_path),
        backdrop_path=_path(dto.backdrop_path),
        release_date=_release_date(dto.release_date),
        homepage=_text(dto.homepage),
        imdb_id=_text(dto.imdb_id),
        runtime=_integer(dto.runtime, 1),
        tagline=_text(dto.tagline),
    )
    return HydratedMovie(details, tuple(people.values()), tuple(credits))
