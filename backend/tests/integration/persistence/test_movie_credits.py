from collections.abc import Callable
from datetime import date

from sqlalchemy import event, func, select, text

from lumiere.adapters.outbound.persistence.models import CreditRow, MovieRow, PersonRow
from lumiere.adapters.outbound.persistence.movie_credits_repository import _PENDING
from lumiere.adapters.outbound.persistence.movie_credits_unit_of_work import (
    PostgresMovieCreditsUnitOfWork,
)
from lumiere.application.ports.movie_credits import PendingMovie
from lumiere.domain.movie_credits import (
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)

type MovieCreditsUows = Callable[[], PostgresMovieCreditsUnitOfWork]


def details(provider_id: int, title: str = "Fresh Title") -> HydratedMovieDetails:
    return HydratedMovieDetails(
        provider_id=provider_id,
        title=title,
        overview="Fresh overview",
        poster_path="/poster.jpg",
        backdrop_path="/backdrop.jpg",
        release_date=date(2001, 12, 7),
        homepage="https://example.test/film",
        imdb_id="tt0000001",
        runtime=116,
        tagline="In or out?",
    )


def cast(credit_id: str, person: int, order: int = 0) -> HydratedCredit:
    return HydratedCredit(
        credit_id, person, "cast", f"Role {credit_id}", None, None, order
    )


def crew(credit_id: str, person: int, job: str = "Director") -> HydratedCredit:
    return HydratedCredit(credit_id, person, "crew", None, "Directing", job, None)


async def seed(uows: MovieCreditsUows, sql: str, **params: object) -> None:
    async with uows() as uow:
        await uow.session.execute(text(sql), params)
        await uow.commit()


async def seed_movie(
    uows: MovieCreditsUows,
    tmdb_id: int,
    *,
    release_date: date | None = date(2000, 1, 1),
    stamped_days_ago: int | None = None,
) -> None:
    await seed(
        uows,
        """
        INSERT INTO movies (tmdb_id, title, overview, release_date, tmdb_last_credits_hydration)
        VALUES (:tmdb_id, 'Stored Title', 'Stored overview', :release_date,
                CASE WHEN CAST(:days AS integer) IS NULL THEN NULL
                     ELSE now() - make_interval(days => CAST(:days AS integer)) END)
        """,
        tmdb_id=tmdb_id,
        release_date=release_date,
        days=stamped_days_ago,
    )


async def movie_ids(uows: MovieCreditsUows) -> dict[int, int]:
    async with uows() as uow:
        rows = (await uow.session.execute(select(MovieRow.tmdb_id, MovieRow.id))).all()
    return {tmdb_id: movie_id for tmdb_id, movie_id in rows}


async def test_pending_orders_by_release_date_desc_then_id_desc_and_skips_undated(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 1, release_date=None)
    await seed_movie(movie_credits_uows, 2, release_date=date(2020, 1, 1))
    await seed_movie(movie_credits_uows, 3, release_date=date(2024, 1, 1))
    await seed_movie(movie_credits_uows, 4, release_date=date(2020, 1, 1))
    await seed_movie(movie_credits_uows, 5, release_date=None)
    ids = await movie_ids(movie_credits_uows)

    async with movie_credits_uows() as uow:
        pending = await uow.movie_credits.pending(10, 7)

    assert pending == [PendingMovie(ids[tmdb_id], tmdb_id) for tmdb_id in (3, 4, 2)]


async def test_pending_order_is_served_by_the_release_date_index(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    async with movie_credits_uows() as uow:
        # Tiny test tables favour a sequential scan; forbid it to ask whether
        # the index can supply the order at all.
        await uow.session.execute(text("SET LOCAL enable_seqscan = off"))
        plan = await uow.session.scalar(
            text("EXPLAIN (FORMAT JSON) " + str(_PENDING)),
            {"limit": 10, "days": 7},
        )

    def nodes(node: dict[str, object]) -> list[dict[str, object]]:
        children = node.get("Plans", [])
        assert isinstance(children, list)
        return [node, *(n for child in children for n in nodes(child))]

    plan_nodes = nodes(plan[0]["Plan"])
    assert "Sort" not in [node["Node Type"] for node in plan_nodes]
    assert "ix_movies_release_date_id" in [
        node.get("Index Name") for node in plan_nodes
    ]


async def test_pending_includes_null_and_stale_excludes_fresh(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 1)
    await seed_movie(movie_credits_uows, 2, stamped_days_ago=8)
    await seed_movie(movie_credits_uows, 3, stamped_days_ago=6)

    async with movie_credits_uows() as uow:
        pending = await uow.movie_credits.pending(10, 7)

    assert sorted(movie.provider_id for movie in pending) == [1, 2]


async def test_pending_respects_limit(movie_credits_uows: MovieCreditsUows) -> None:
    for tmdb_id in range(1, 6):
        await seed_movie(movie_credits_uows, tmdb_id)

    async with movie_credits_uows() as uow:
        pending = await uow.movie_credits.pending(3, 7)

    assert [movie.provider_id for movie in pending] == [5, 4, 3]


async def capture_writes(uow: PostgresMovieCreditsUnitOfWork) -> list[str]:
    statements: list[str] = []

    def capture(
        conn: object,
        cursor: object,
        stmt: str,
        params: object,
        context: object,
        many: bool,
    ) -> None:
        sql = stmt.lstrip()
        if sql.upper().startswith(("INSERT", "UPDATE", "DELETE", "WITH")):
            statements.append(sql)

    connection = await uow.session.connection()
    event.listen(connection.sync_connection, "before_cursor_execute", capture)
    return statements


async def test_write_is_one_statement(movie_credits_uows: MovieCreditsUows) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed_movie(movie_credits_uows, 162)
    await seed_movie(movie_credits_uows, 163)
    batch = [
        HydratedMovie(
            details(161), (CreditPerson(1, "One", None),), (cast("c-161", 1),)
        ),
        HydratedMovie(
            details(162), (CreditPerson(2, "Two", None),), (cast("c-162", 2),)
        ),
    ]

    async with movie_credits_uows() as uow:
        statements = await capture_writes(uow)
        await uow.movie_credits.write(batch, [163])
        await uow.commit()

    assert len(statements) == 1


async def test_write_upserts_movie_details_and_stamps(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161, release_date=None)

    async with movie_credits_uows() as uow:
        transaction_time = await uow.session.scalar(select(func.now()))
        await uow.movie_credits.write([HydratedMovie(details(161), (), ())], [])
        await uow.commit()

    async with movie_credits_uows() as uow:
        movie = (await uow.session.scalars(select(MovieRow))).one()
        assert (
            movie.tmdb_id,
            movie.title,
            movie.overview,
            movie.tmdb_poster_path,
            movie.tmdb_backdrop_path,
            movie.release_date,
            movie.homepage,
            movie.imdb_id,
            movie.runtime,
            movie.tagline,
        ) == (
            161,
            "Fresh Title",
            "Fresh overview",
            "/poster.jpg",
            "/backdrop.jpg",
            date(2001, 12, 7),
            "https://example.test/film",
            "tt0000001",
            116,
            "In or out?",
        )
        assert movie.tmdb_last_credits_hydration == transaction_time


async def test_write_creates_new_people_and_links_credits(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    movie = HydratedMovie(
        details(161),
        (
            CreditPerson(1461, "George Clooney", "/clooney.jpg"),
            CreditPerson(1, "Dir", None),
        ),
        (cast("c-cast", 1461), crew("c-crew", 1)),
    )

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write([movie], [])
        await uow.commit()

    async with movie_credits_uows() as uow:
        rows = (
            await uow.session.execute(
                select(
                    CreditRow.tmdb_id,
                    CreditRow.credit_type,
                    CreditRow.credit_character,
                    CreditRow.credit_order,
                    CreditRow.credit_department,
                    CreditRow.credit_job,
                    PersonRow.tmdb_id,
                    PersonRow.name,
                    PersonRow.tmdb_profile_path,
                    MovieRow.tmdb_id,
                )
                .join(PersonRow, PersonRow.id == CreditRow.person_id)
                .join(MovieRow, MovieRow.id == CreditRow.movie_id)
                .order_by(CreditRow.tmdb_id)
            )
        ).all()
    assert [tuple(row) for row in rows] == [
        (
            "c-cast",
            "cast",
            "Role c-cast",
            0,
            None,
            None,
            1461,
            "George Clooney",
            "/clooney.jpg",
            161,
        ),
        ("c-crew", "crew", None, None, "Directing", "Director", 1, "Dir", None, 161),
    ]


async def test_write_same_person_twice_in_batch(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed_movie(movie_credits_uows, 162)
    person = CreditPerson(7, "Both", None)
    batch = [
        HydratedMovie(details(161), (person,), (cast("a-cast", 7), crew("a-crew", 7))),
        HydratedMovie(
            details(162), (CreditPerson(7, "Both Later", None),), (cast("b-cast", 7),)
        ),
    ]

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write(batch, [])
        await uow.commit()

    async with movie_credits_uows() as uow:
        people = (await uow.session.scalars(select(PersonRow))).all()
        credits = (await uow.session.scalars(select(CreditRow))).all()
        assert [(p.tmdb_id, p.name) for p in people] == [(7, "Both")]
        assert len(credits) == 3
        assert {credit.person_id for credit in credits} == {people[0].id}


async def test_write_preserves_existing_person_fields(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed(
        movie_credits_uows,
        """
        INSERT INTO people (tmdb_id, name, known_for_department, known_for,
                            tmdb_profile_path, tmdb_last_movies_hydration)
        VALUES (7, 'Old Name', 'Acting', '["X"]', '/old.jpg', '2026-01-02T00:00:00Z')
        """,
    )

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write(
            [
                HydratedMovie(
                    details(161),
                    (CreditPerson(7, "New Name", "/new.jpg"),),
                    (cast("c", 7),),
                )
            ],
            [],
        )
        await uow.commit()

    async with movie_credits_uows() as uow:
        person = (await uow.session.scalars(select(PersonRow))).one()
        assert (person.name, person.tmdb_profile_path) == ("New Name", "/new.jpg")
        assert person.known_for_department == "Acting"
        assert person.known_for == ["X"]
        assert person.tmdb_last_movies_hydration is not None
        assert (
            person.tmdb_last_movies_hydration.isoformat() == "2026-01-02T00:00:00+00:00"
        )


async def test_write_keeps_credits_not_in_payload(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed(
        movie_credits_uows,
        """
        INSERT INTO people (tmdb_id, name, known_for) VALUES (9, 'Followed', '[]');
        INSERT INTO credits (tmdb_id, movie_id, person_id, credit_type, credit_order)
        SELECT 'from-filmography', movies.id, people.id, 'cast', 40
        FROM movies, people WHERE movies.tmdb_id = 161 AND people.tmdb_id = 9
        """,
    )

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write(
            [
                HydratedMovie(
                    details(161), (CreditPerson(1, "One", None),), (cast("new", 1),)
                )
            ],
            [],
        )
        await uow.commit()

    async with movie_credits_uows() as uow:
        credit_ids = (
            await uow.session.scalars(
                select(CreditRow.tmdb_id).order_by(CreditRow.tmdb_id)
            )
        ).all()
    assert credit_ids == ["from-filmography", "new"]


async def test_write_updates_existing_credit_by_tmdb_id(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed(
        movie_credits_uows,
        """
        INSERT INTO people (tmdb_id, name, known_for) VALUES (1, 'One', '[]');
        INSERT INTO credits (tmdb_id, movie_id, person_id, credit_type, credit_character, credit_order)
        SELECT 'shared', movies.id, people.id, 'cast', 'Old Role', 9
        FROM movies, people WHERE movies.tmdb_id = 161 AND people.tmdb_id = 1
        """,
    )

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write(
            [
                HydratedMovie(
                    details(161),
                    (CreditPerson(1, "One", None),),
                    (cast("shared", 1, 2),),
                )
            ],
            [],
        )
        await uow.commit()

    async with movie_credits_uows() as uow:
        credit = (await uow.session.scalars(select(CreditRow))).one()
        assert (credit.credit_character, credit.credit_order) == ("Role shared", 2)


async def test_stamp_only_sets_only_timestamp(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed_movie(movie_credits_uows, 162)

    async with movie_credits_uows() as uow:
        transaction_time = await uow.session.scalar(select(func.now()))
        await uow.movie_credits.write([HydratedMovie(details(162), (), ())], [161])
        await uow.commit()

    async with movie_credits_uows() as uow:
        movie = (
            await uow.session.scalars(select(MovieRow).where(MovieRow.tmdb_id == 161))
        ).one()
        assert (movie.title, movie.overview, movie.release_date) == (
            "Stored Title",
            "Stored overview",
            date(2000, 1, 1),
        )
        assert (
            movie.tmdb_backdrop_path,
            movie.homepage,
            movie.imdb_id,
            movie.runtime,
            movie.tagline,
        ) == (None, None, None, None, None)
        assert movie.tmdb_last_credits_hydration == transaction_time


async def test_write_with_only_stamp_only_rows(
    movie_credits_uows: MovieCreditsUows,
) -> None:
    await seed_movie(movie_credits_uows, 161)
    await seed_movie(movie_credits_uows, 162)

    async with movie_credits_uows() as uow:
        await uow.movie_credits.write([], [161, 162])
        await uow.commit()

    async with movie_credits_uows() as uow:
        pending = await uow.movie_credits.pending(10, 7)
    assert pending == []
