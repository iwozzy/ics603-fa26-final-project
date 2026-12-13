from datetime import date

from lumiere.domain.movie_credits import (
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)
from lumiere.domain.movie_details import (
    CreditType,
    MovieCredit,
    StoredCredit,
    merge_credits,
)

PHOTO = "https://image.tmdb.org/t/p/w180_and_h180_face"


def stored(
    row_id: int,
    credit_id: str,
    person: int,
    *,
    id: int | None = None,
    credit_type: CreditType = "cast",
    order: int | None = None,
    character: str | None = None,
    job: str | None = None,
    name: str | None = None,
) -> StoredCredit:
    return StoredCredit(
        MovieCredit(
            id=id if id is not None else person // 10,
            provider="tmdb",
            provider_id=person,
            name=name or f"Person {person}",
            profile_image_url=None,
            credit_type=credit_type,
            credit_character=character,
            credit_order=order,
            credit_department="Acting" if credit_type == "cast" else "Crew",
            credit_job=job,
        ),
        row_id=row_id,
        provider_credit_id=credit_id,
    )


def fetched_credit(
    credit_id: str,
    person: int,
    *,
    credit_type: CreditType = "cast",
    order: int | None = None,
    character: str | None = None,
    job: str | None = None,
) -> HydratedCredit:
    department = "Acting" if credit_type == "cast" else "Crew"
    return HydratedCredit(
        credit_id, person, credit_type, character, department, job, order
    )


def fetched(
    credits: tuple[HydratedCredit, ...], people: tuple[CreditPerson, ...] = ()
) -> HydratedMovie:
    known = {p.provider_id for p in people}
    people = people + tuple(
        CreditPerson(c.person_provider_id, f"Person {c.person_provider_id}", None)
        for c in credits
        if c.person_provider_id not in known
    )
    # One CreditPerson per person, as the F012 mapper gives.
    unique = tuple({p.provider_id: p for p in people}.values())
    details = HydratedMovieDetails(
        1, "Movie", None, None, None, date(2001, 1, 1), None, None, None, None
    )
    return HydratedMovie(details, unique, credits)


def ids(credits: tuple[MovieCredit, ...]) -> list[tuple[str, int, str | None]]:
    return [
        (c.credit_type, c.provider_id, c.credit_character or c.credit_job)
        for c in credits
    ]


def test_union_by_credit_id() -> None:
    a = stored(1, "a1", 100, order=0, character="A")
    b = stored(2, "b1", 200, order=1, character="B")
    result = merge_credits(
        [a, b],
        fetched(
            (
                fetched_credit("b1", 200, order=1, character="B"),
                fetched_credit("c1", 300, order=2, character="C"),
            )
        ),
    )
    assert ids(result) == [
        ("cast", 100, "A"),
        ("cast", 200, "B"),
        ("cast", 300, "C"),
    ]


def test_order_matches_the_database() -> None:
    crew_bb = stored(7, "bb", 100, credit_type="crew", job="Stored 7")
    crew_ff = stored(3, "ff", 200, credit_type="crew", job="Stored 3")
    cast_late = stored(9, "c9", 400, order=5, character="Late")
    result = merge_credits(
        [crew_bb, crew_ff, cast_late],
        fetched(
            (
                fetched_credit("cc", 500, credit_type="crew", job="New cc"),
                fetched_credit("aa", 600, credit_type="crew", job="New aa"),
                fetched_credit("c0", 700, order=0, character="Lead"),
            )
        ),
    )
    assert [c.credit_character or c.credit_job for c in result] == [
        "Lead",
        "Late",
        "Stored 3",
        "Stored 7",
        "New aa",
        "New cc",
    ]


def test_stored_credit_takes_tmdb_fields_and_person() -> None:
    old = stored(4, "b1", 200, id=17, order=3, character="Old", name="Old Name")
    result = merge_credits(
        [old],
        fetched(
            (fetched_credit("b1", 200, order=1, character="New"),),
            (CreditPerson(200, "New Name", "/new.jpg"),),
        ),
    )
    [credit] = result
    assert credit.credit_character == "New"
    assert credit.credit_order == 1
    assert credit.name == "New Name"
    assert credit.profile_image_url == PHOTO + "/new.jpg"
    assert credit.id == 17


def test_people_id_carries_to_new_credits_of_a_stored_person() -> None:
    cast = stored(1, "cast-287", 287, id=17, order=0, character="Lead")
    result = merge_credits(
        [cast],
        fetched(
            (
                fetched_credit("cast-287", 287, order=0, character="Lead"),
                fetched_credit("crew-287", 287, credit_type="crew", job="Producer"),
                fetched_credit("crew-999", 999, credit_type="crew", job="Writer"),
            )
        ),
    )
    by_job = {c.credit_job: c for c in result if c.credit_type == "crew"}
    assert by_job["Producer"].id == 17
    assert by_job["Producer"].provider_id == 287
    assert by_job["Writer"].id is None
    assert by_job["Writer"].provider_id == 999
    assert len(result) == 3


def test_empty_fetch_keeps_stored() -> None:
    credits = [
        stored(1, "a1", 100, order=0, character="A"),
        stored(2, "d1", 200, credit_type="crew", job="Director"),
    ]
    assert merge_credits(credits, fetched(())) == tuple(s.credit for s in credits)
