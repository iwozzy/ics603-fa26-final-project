import asyncio
from typing import override
from uuid import uuid4

import pytest

from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_search import MovieSearchCandidate
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.search import FakeAdmission, FakeClock


@pytest.fixture
def context() -> GuestContext:
    return GuestContext(uuid4(), "synthetic-ip")


async def test_movie_order_limit_and_one_charge(context: GuestContext) -> None:
    candidates = tuple(sample_movie(i + 1) for i in range(10))
    admission = FakeAdmission()

    class OrderedCatalog(FakeMovieCatalog):
        @override
        async def search_first_page(
            self, query: str
        ) -> tuple[MovieSearchCandidate, ...]:
            assert admission.admissions == 1
            return await super().search_first_page(query)

    catalog = OrderedCatalog(candidates)
    result = await SearchMovies(
        catalog, admission, FakeClock(), FakeMoviesQueue()
    ).execute(" About Time ", context)
    assert result.query == "About Time"
    assert result.movies == candidates[:7]
    assert catalog.queries == ["About Time"]
    assert admission.admissions == 1


@pytest.mark.parametrize(
    "movies",
    [
        (),
        tuple(sample_movie(i + 1) for i in range(3)),
        (sample_movie(), sample_movie(title="Another")),
    ],
)
async def test_movie_short_empty_and_duplicate_pages(
    context: GuestContext, movies: tuple[MovieSearchCandidate, ...]
) -> None:
    catalog = FakeMovieCatalog(movies)
    result = await SearchMovies(
        catalog, FakeAdmission(), FakeClock(), FakeMoviesQueue()
    ).execute("Title", context)
    assert result.movies == movies
    assert catalog.queries == ["Title"]


@pytest.mark.parametrize("raw", ["", "  ", "😀" * 2001])
async def test_invalid_movie_query_never_charges_or_dispatches(
    context: GuestContext, raw: str
) -> None:
    catalog, admission, queue = (
        FakeMovieCatalog((sample_movie(),)),
        FakeAdmission(),
        FakeMoviesQueue(),
    )
    with pytest.raises(SearchFailed, match="invalid_query"):
        await SearchMovies(catalog, admission, FakeClock(), queue).execute(raw, context)
    assert catalog.queries == []
    assert admission.admissions == 0
    assert queue.batches == []


async def test_movie_rejection_never_dispatches(context: GuestContext) -> None:
    catalog, queue = FakeMovieCatalog((sample_movie(),)), FakeMoviesQueue()
    with pytest.raises(SearchFailed, match="quota"):
        await SearchMovies(
            catalog, FakeAdmission(SearchFailed("quota")), FakeClock(), queue
        ).execute("Title", context)
    assert catalog.queries == []
    assert queue.batches == []


@pytest.mark.parametrize(
    "error", [RuntimeError("private provider detail"), asyncio.CancelledError()]
)
async def test_movie_failure_or_cancellation_retains_charge(
    context: GuestContext, error: BaseException
) -> None:
    catalog, admission, queue = (
        FakeMovieCatalog((sample_movie(),), error=error),
        FakeAdmission(),
        FakeMoviesQueue(),
    )
    expected = (
        asyncio.CancelledError
        if isinstance(error, asyncio.CancelledError)
        else SearchFailed
    )
    with pytest.raises(expected) as caught:
        await SearchMovies(catalog, admission, FakeClock(), queue).execute(
            "Title", context
        )
    assert queue.batches == []
    if isinstance(caught.value, SearchFailed):
        assert str(caught.value) == "provider"
    assert catalog.queries == ["Title"]
    assert admission.admissions == 1


async def test_selected_movies_are_offered_once(context: GuestContext) -> None:
    candidates = tuple(sample_movie(i + 1) for i in range(10))
    queue = FakeMoviesQueue()
    result = await SearchMovies(
        FakeMovieCatalog(candidates), FakeAdmission(), FakeClock(), queue
    ).execute("Title", context)
    assert queue.batches == [candidates[:7]] and result.movies == candidates[:7]


async def test_empty_result_offers_nothing(context: GuestContext) -> None:
    queue = FakeMoviesQueue()
    result = await SearchMovies(
        FakeMovieCatalog(()), FakeAdmission(), FakeClock(), queue
    ).execute("Title", context)
    assert result.movies == () and queue.batches == []


@pytest.mark.parametrize(
    "queue",
    [FakeMoviesQueue(accepted=False), FakeMoviesQueue(error=RuntimeError("full"))],
    ids=["rejected", "raises"],
)
async def test_queue_rejection_or_error_never_fails_search(
    context: GuestContext, queue: FakeMoviesQueue
) -> None:
    candidates = tuple(sample_movie(i + 1) for i in range(3))
    result = await SearchMovies(
        FakeMovieCatalog(candidates), FakeAdmission(), FakeClock(), queue
    ).execute("Title", context)
    assert result.movies == candidates
