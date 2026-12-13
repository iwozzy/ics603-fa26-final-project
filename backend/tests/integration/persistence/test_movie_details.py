from collections.abc import Callable
from datetime import date

from lumiere.adapters.outbound.persistence.models import (
    CreditRow,
    MovieRow,
    PersonRow,
    WatchlistRow,
)
from lumiere.adapters.outbound.persistence.movie_details_unit_of_work import (
    PostgresMovieDetailsUnitOfWork,
)
from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
    PostgresTimelineUnitOfWork,
)
from lumiere.domain.access import GuestContext
from lumiere.domain.movie_details import MovieCredit, MovieDetails
from tests.integration.persistence.test_timeline import seed_owners

type DetailsUows = Callable[[], PostgresMovieDetailsUnitOfWork]
type TimelineUows = Callable[[], PostgresTimelineUnitOfWork]

DAY = date(2022, 8, 3)


def credit(
    movie_id: int,
    person_id: int,
    key: str,
    credit_type: str = "cast",
    **fields: object,
) -> CreditRow:
    return CreditRow(
        tmdb_id=key,
        movie_id=movie_id,
        person_id=person_id,
        credit_type=credit_type,
        **fields,
    )


async def add_movie(
    uow: PostgresTimelineUnitOfWork,
    tmdb_id: int,
    *,
    release_date: date | None = DAY,
    poster: str | None = None,
) -> int:
    movie = MovieRow(
        tmdb_id=tmdb_id,
        title=f"Movie {tmdb_id}",
        overview=f"About {tmdb_id}",
        release_date=release_date,
        tmdb_poster_path=poster,
    )
    uow.session.add(movie)
    await uow.session.flush()
    return movie.id


async def read(
    factory: DetailsUows, owner: GuestContext, movie_id: int, *, with_credits: bool
) -> MovieDetails | None:
    async with factory() as uow:
        return await uow.movie_details.read(
            owner.profile_id, movie_id, with_credits=with_credits
        )


async def test_details_visible_through_followed_credit(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        movie_id = await add_movie(uow, 1, poster="/x.jpg")
        uow.session.add(credit(movie_id, 1, "c-1", credit_character="Ladybug"))
        await uow.commit()
    details = await read(movie_details_uows, owner, movie_id, with_credits=True)
    assert details is not None
    assert (details.id, details.title, details.overview, details.release_date) == (
        movie_id,
        "Movie 1",
        "About 1",
        DAY,
    )
    assert details.poster_image_url == "https://image.tmdb.org/t/p/w500/x.jpg"
    assert details.credits is not None and [c.id for c in details.credits] == [1]


async def test_details_visible_through_own_watchlist(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        movie_id = await add_movie(uow, 1)
        uow.session.add(
            WatchlistRow(profile_id=owner.profile_id, movie_id=movie_id, seen=False)
        )
        await uow.commit()
    details = await read(movie_details_uows, owner, movie_id, with_credits=True)
    assert details is not None and details.id == movie_id
    assert details.credits == ()
    assert details.poster_image_url is None


async def test_details_hidden_outside_own_timeline(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, other = await seed_owners(uow)
        others_watchlist = await add_movie(uow, 1)
        others_follow = await add_movie(uow, 2)
        undated = await add_movie(uow, 3, release_date=None)
        uow.session.add_all(
            [
                WatchlistRow(
                    profile_id=other.profile_id, movie_id=others_watchlist, seen=False
                ),
                credit(others_follow, 3, "c-3"),
                credit(undated, 1, "c-undated"),
            ]
        )
        await uow.commit()
    for movie_id in (others_watchlist, others_follow, undated, 10**12):
        for with_credits in (True, False):
            assert (
                await read(
                    movie_details_uows, owner, movie_id, with_credits=with_credits
                )
                is None
            )
    # The same movies are visible to the guest whose timeline they are on.
    assert (
        await read(movie_details_uows, other, others_watchlist, with_credits=False)
        is not None
    )
    assert (
        await read(movie_details_uows, other, others_follow, with_credits=False)
        is not None
    )


async def test_credits_fields_and_order(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        uow.session.add(
            PersonRow(id=4, tmdb_id=104, name="Pictured", tmdb_profile_path="/p.jpg")
        )
        await uow.session.flush()
        movie_id = await add_movie(uow, 1)
        uow.session.add_all(
            [
                credit(
                    movie_id,
                    1,
                    "cast-2",
                    credit_character="Second",
                    credit_order=2,
                    credit_department="Acting",
                ),
                credit(movie_id, 2, "cast-none", credit_character=None),
                credit(
                    movie_id,
                    4,
                    "cast-0",
                    credit_character="Lead",
                    credit_order=0,
                    credit_department="Acting",
                ),
            ]
        )
        await uow.session.flush()
        uow.session.add(
            credit(
                movie_id,
                2,
                "crew-b",
                "crew",
                credit_department="Writing",
                credit_job="Writer B",
            )
        )
        await uow.session.flush()
        uow.session.add(
            credit(
                movie_id,
                1,
                "crew-a",
                "crew",
                credit_department="Directing",
                credit_job="Director A",
            )
        )
        await uow.commit()
    details = await read(movie_details_uows, owner, movie_id, with_credits=True)
    assert details is not None and details.credits is not None
    assert [(c.credit_type, c.credit_order) for c in details.credits] == [
        ("cast", 0),
        ("cast", 2),
        ("cast", None),
        ("crew", None),
        ("crew", None),
    ]
    assert [c.credit_job for c in details.credits[3:]] == ["Writer B", "Director A"]
    assert details.credits[0] == MovieCredit(
        id=4,
        provider="tmdb",
        provider_id=104,
        name="Pictured",
        profile_image_url="https://image.tmdb.org/t/p/w180_and_h180_face/p.jpg",
        credit_type="cast",
        credit_character="Lead",
        credit_order=0,
        credit_department="Acting",
        credit_job=None,
    )
    assert details.credits[1].profile_image_url is None
    assert details.credits[4] == MovieCredit(
        id=1,
        provider="tmdb",
        provider_id=101,
        name="Actor",
        profile_image_url=None,
        credit_type="crew",
        credit_character=None,
        credit_order=None,
        credit_department="Directing",
        credit_job="Director A",
    )


async def test_credits_carry_people_tmdb_id(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        movie_id = await add_movie(uow, 1)
        uow.session.add(credit(movie_id, 2, "c-2", "crew", credit_job="Director"))
        await uow.commit()
    details = await read(movie_details_uows, owner, movie_id, with_credits=True)
    assert details is not None and details.credits is not None
    [stored] = details.credits
    assert (stored.id, stored.provider, stored.provider_id) == (2, "tmdb", 102)


async def test_without_credits_returns_none_credits(
    timeline_uows: TimelineUows, movie_details_uows: DetailsUows
) -> None:
    async with timeline_uows() as uow:
        owner, _ = await seed_owners(uow)
        movie_id = await add_movie(uow, 1)
        uow.session.add(credit(movie_id, 1, "c-1"))
        await uow.commit()
    details = await read(movie_details_uows, owner, movie_id, with_credits=False)
    assert details is not None and details.credits is None
