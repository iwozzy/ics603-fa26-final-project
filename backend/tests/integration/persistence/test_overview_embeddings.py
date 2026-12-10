from collections.abc import Callable, Mapping, Sequence
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import event, text

from lumiere.adapters.outbound.persistence.models import (
    CreditRow,
    FollowRow,
    GuestProfileRow,
    MovieRow,
    PersonRow,
    WatchlistRow,
)
from lumiere.adapters.outbound.persistence.overview_embedding_unit_of_work import (
    PostgresOverviewEmbeddingUnitOfWork,
)
from lumiere.application.ports.overview_embeddings import PendingOverview

type OverviewUows = Callable[[], PostgresOverviewEmbeddingUnitOfWork]

DAY = date(2020, 1, 1)


def vector(*leading: float) -> list[float]:
    return [*leading] + [0.0] * (1536 - len(leading))


E0 = vector(1.0)
E1 = vector(0.0, 1.0)


async def seed_people(uow: PostgresOverviewEmbeddingUnitOfWork) -> tuple[UUID, UUID]:
    first, second = uuid4(), uuid4()
    uow.session.add_all(
        [
            GuestProfileRow(id=first),
            GuestProfileRow(id=second),
            PersonRow(id=1, tmdb_id=101, name="Followed by first"),
            PersonRow(id=2, tmdb_id=102, name="Followed by second"),
            PersonRow(id=3, tmdb_id=103, name="Unfollowed"),
        ]
    )
    await uow.session.flush()
    uow.session.add_all(
        [
            FollowRow(profile_id=first, person_id=1),
            FollowRow(profile_id=second, person_id=2),
        ]
    )
    await uow.session.flush()
    return first, second


async def add_movie(
    uow: PostgresOverviewEmbeddingUnitOfWork,
    tmdb_id: int,
    overview: str | None,
    *,
    people: tuple[int, ...] = (1,),
    release_date: date | None = DAY,
    embedding: list[float] | None = None,
) -> int:
    movie = MovieRow(
        tmdb_id=tmdb_id,
        title=f"Movie {tmdb_id}",
        overview=overview,
        release_date=release_date,
        embedding=embedding,
    )
    uow.session.add(movie)
    await uow.session.flush()
    uow.session.add_all(
        [
            CreditRow(
                tmdb_id=f"credit-{tmdb_id}-{person}",
                movie_id=movie.id,
                person_id=person,
                credit_type="cast",
            )
            for person in people
        ]
    )
    await uow.session.flush()
    return movie.id


async def stored(uows: OverviewUows, movie_id: int) -> str | None:
    async with uows() as uow:
        return await uow.session.scalar(
            text("SELECT embedding::text FROM movies WHERE id = :id"), {"id": movie_id}
        )


def as_text(values: list[float]) -> str:
    return (
        "[" + ",".join(str(int(v)) if v.is_integer() else str(v) for v in values) + "]"
    )


async def test_pending_selects_only_timeline_eligible_unembedded_movies(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        await seed_people(uow)
        shared = await add_movie(uow, 1, "Shared story", people=(1, 2))
        await add_movie(uow, 2, "Unfollowed story", people=(3,))
        await add_movie(uow, 3, "Undated story", release_date=None)
        await add_movie(uow, 4, None)
        await add_movie(uow, 5, "")
        await add_movie(uow, 6, "  \n")
        await add_movie(uow, 7, "Already embedded", embedding=E0)
        second = await add_movie(uow, 8, "Second followed story", people=(2,))
        await uow.commit()

    async with overview_uows() as uow:
        pending = await uow.overviews.pending(2048, 600_000)
    assert pending == [
        PendingOverview(shared, "Shared story"),
        PendingOverview(second, "Second followed story"),
    ]


async def test_pending_includes_any_guests_watchlist_movies(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        first, second = await seed_people(uow)
        saved = await add_movie(uow, 1, "Saved story", people=())
        await add_movie(uow, 2, "Unsaved story", people=())
        undated = await add_movie(uow, 3, "Undated saved", people=(), release_date=None)
        blank = await add_movie(uow, 4, None, people=())
        both = await add_movie(uow, 5, "Followed and saved", people=(1,))
        uow.session.add_all(
            [
                WatchlistRow(profile_id=second, movie_id=movie_id)
                for movie_id in (saved, undated, blank)
            ]
            + [WatchlistRow(profile_id=first, movie_id=both)]
        )
        await uow.commit()

    async with overview_uows() as uow:
        pending = await uow.overviews.pending(2048, 600_000)
    assert pending == [
        PendingOverview(saved, "Saved story"),
        PendingOverview(both, "Followed and saved"),
    ]


async def test_pending_respects_limit_and_character_budget(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        await seed_people(uow)
        ids = [
            await add_movie(uow, number, overview)
            for number, overview in enumerate(
                ("a" * 10, "b" * 5, "c" * 5, "d" * 5), start=1
            )
        ]
        await uow.commit()

    async def pending(limit: int, budget: int) -> list[int]:
        async with overview_uows() as uow:
            return [row.movie_id for row in await uow.overviews.pending(limit, budget)]

    assert await pending(2048, 9) == ids[:1]
    assert await pending(2048, 10) == ids[:1]
    assert await pending(2048, 19) == ids[:2]
    assert await pending(2048, 20) == ids[:3]
    assert await pending(2048, 1000) == ids
    assert await pending(2, 1000) == ids[:2]


async def test_store_never_replaces_existing_embedding(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        await seed_people(uow)
        existing = await add_movie(uow, 1, "Existing", embedding=E0)
        empty = await add_movie(uow, 2, "Empty")
        await uow.commit()

    async with overview_uows() as uow:
        written = await uow.overviews.store([(existing, tuple(E1)), (empty, tuple(E1))])
        await uow.commit()
    assert written == 1
    assert await stored(overview_uows, existing) == as_text(E0)
    assert await stored(overview_uows, empty) == as_text(E1)


async def test_store_writes_all_rows_in_one_commit(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        await seed_people(uow)
        ids = [await add_movie(uow, number, f"Story {number}") for number in (1, 2, 3)]
        await uow.commit()

    statements: list[str] = []

    def capture(
        conn: object,
        cursor: object,
        statement: str,
        params: object,
        context: object,
        many: bool,
    ) -> None:
        if statement.lstrip().upper().startswith("UPDATE"):
            statements.append(statement)

    async with overview_uows() as uow:
        connection = await uow.session.connection()
        assert connection.sync_connection is not None
        engine = connection.sync_connection.engine
        event.listen(engine, "before_cursor_execute", capture)
        try:
            written = await uow.overviews.store(
                [(movie_id, tuple(vector(float(movie_id)))) for movie_id in ids]
            )
            assert all(
                [await stored(overview_uows, movie_id) is None for movie_id in ids]
            )
            await uow.commit()
        finally:
            event.remove(engine, "before_cursor_execute", capture)
    assert written == 3
    assert len(statements) == 1
    for movie_id in ids:
        assert await stored(overview_uows, movie_id) == as_text(vector(float(movie_id)))


def payload_bytes(value: object) -> int:
    from pgvector import Vector

    if isinstance(value, Vector):
        return len(value.to_binary())
    if isinstance(value, str):
        return len(value.encode())
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, Mapping):
        return sum(payload_bytes(item) for item in value.values())
    if isinstance(value, Sequence):
        return sum(payload_bytes(item) for item in value)
    return 8


async def test_store_binds_vectors_compactly_and_keeps_float4_values(
    overview_uows: OverviewUows,
) -> None:
    async with overview_uows() as uow:
        await seed_people(uow)
        ids = [
            await add_movie(uow, number, f"Story {number}") for number in range(1, 9)
        ]
        await uow.commit()
    # Realistic provider values: printed as text, each float4 takes ~20 characters.
    vectors = {
        movie_id: tuple(
            ((index * 7919 + movie_id) % 997) / 997 - 0.5 for index in range(1536)
        )
        for movie_id in ids
    }
    sent: list[object] = []

    def capture(
        conn: object,
        cursor: object,
        statement: str,
        params: object,
        context: object,
        many: bool,
    ) -> None:
        if statement.lstrip().upper().startswith("UPDATE"):
            sent.append(params)

    async with overview_uows() as uow:
        connection = await uow.session.connection()
        assert connection.sync_connection is not None
        engine = connection.sync_connection.engine
        event.listen(engine, "before_cursor_execute", capture)
        try:
            assert await uow.overviews.store(list(vectors.items())) == len(ids)
            await uow.commit()
        finally:
            event.remove(engine, "before_cursor_execute", capture)

    # Binary float4 is 4 bytes per dimension; text would be about five times larger.
    assert payload_bytes(sent) <= len(ids) * (1536 * 4 + 64)
    async with overview_uows() as uow:
        for movie_id, values in vectors.items():
            from pgvector import Vector

            assert await uow.session.scalar(
                text(
                    "SELECT embedding = CAST(:expected AS vector) FROM movies WHERE id = :id"
                ),
                {"id": movie_id, "expected": Vector(list(values)).to_text()},
            )
