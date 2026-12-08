from collections.abc import Callable
from datetime import date
from uuid import uuid4

import httpx
from sqlalchemy import select

from lumiere.adapters.outbound.clients.tmdb_movies.client import TMDBMovieCatalog
from lumiere.adapters.outbound.persistence.models import (
    CounterRow,
    CreditRow,
    MovieRow,
    PersonRow,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.domain.access import GuestContext, UsagePolicy
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMoviesQueue
from tests.fakes.search import FakeClock


async def test_movie_search_offers_selection_without_writing_catalog_rows(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    clock = FakeClock()
    async with uows() as uow:
        person = PersonRow(
            id=33,
            tmdb_id=401,
            name="Stored Person",
            tmdb_last_movies_hydration=clock.now(),
        )
        movie = MovieRow(
            tmdb_id=122906,
            title="Stored Title",
            overview="Stored overview",
            release_date=date(2013, 1, 2),
            tmdb_poster_path="/stored.jpg",
            tmdb_last_credits_hydration=clock.now(),
        )
        uow.session.add_all([person, movie])
        await uow.session.flush()
        uow.session.add(
            CreditRow(
                tmdb_id="stored-credit",
                movie_id=movie.id,
                person_id=person.id,
                credit_type="cast",
                credit_character="Stored character",
            )
        )
        await uow.commit()

    async def snapshot() -> list[list[dict[str, object]]]:
        async with uows() as uow:
            return [
                [
                    dict(row)
                    for row in (
                        await uow.session.execute(
                            select(model.__table__).order_by(model.id)
                        )
                    ).mappings()
                ]
                for model in (PersonRow, MovieRow, CreditRow)
            ]

    before = await snapshot()
    admission = UsageAdmissionService(uows, UsagePolicy(*(100 for _ in range(16))))
    await admission.start(clock.now())
    payload = {
        "results": [
            {
                "id": 122906,
                "title": "Changed provider title",
                "overview": "Changed overview",
            },
            {"id": 593954, "title": "New result"},
        ]
    }
    try:
        async with httpx.AsyncClient(
            base_url="https://provider.test",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)),
        ) as client:
            queue = FakeMoviesQueue()
            search = SearchMovies(
                TMDBMovieCatalog(client), AdmittingGate(admission, clock), queue
            )
            context = GuestContext(uuid4(), "synthetic")
            for _ in range(2):
                result = await search.execute("Title", context)
                assert [m.provider_id for m in result.movies] == [122906, 593954]
        await admission.drain()
        assert await snapshot() == before
        assert [[m.provider_id for m in b] for b in queue.batches] == [
            [122906, 593954]
        ] * 2
        async with uows() as uow:
            total = await uow.session.scalar(
                select(CounterRow.count).where(
                    CounterRow.scope == "global",
                    CounterRow.subject == "all",
                    CounterRow.feature == "people_provider",
                    CounterRow.window == "total",
                )
            )
            assert total == 2
    finally:
        await admission.close()
