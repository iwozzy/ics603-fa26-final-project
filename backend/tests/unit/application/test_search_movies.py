import asyncio
from typing import override
from uuid import uuid4

import pytest

from lumiere.application.provider_dispatch import ProviderDispatch
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed, SearchThrottled
from lumiere.domain.movie_search import MovieSearchCandidate
from tests.fakes.gate import AdmittingGate, RecordingGate
from tests.fakes.hydration import ControlledHydrationClock, RecordingAdmission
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
        catalog, AdmittingGate(admission, FakeClock()), FakeMoviesQueue()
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
        catalog, AdmittingGate(FakeAdmission(), FakeClock()), FakeMoviesQueue()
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
        await SearchMovies(
            catalog, AdmittingGate(admission, FakeClock()), queue
        ).execute(raw, context)
    assert catalog.queries == []
    assert admission.admissions == 0
    assert queue.batches == []


async def test_movie_rejection_never_dispatches(context: GuestContext) -> None:
    catalog, queue = FakeMovieCatalog((sample_movie(),)), FakeMoviesQueue()
    with pytest.raises(SearchFailed, match="quota"):
        await SearchMovies(
            catalog,
            AdmittingGate(FakeAdmission(SearchFailed("quota")), FakeClock()),
            queue,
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
        await SearchMovies(
            catalog, AdmittingGate(admission, FakeClock()), queue
        ).execute("Title", context)
    assert queue.batches == []
    if isinstance(caught.value, SearchFailed):
        assert str(caught.value) == "provider"
    assert catalog.queries == ["Title"]
    assert admission.admissions == 1


async def test_selected_movies_are_offered_once(context: GuestContext) -> None:
    candidates = tuple(sample_movie(i + 1) for i in range(10))
    queue = FakeMoviesQueue()
    result = await SearchMovies(
        FakeMovieCatalog(candidates), AdmittingGate(FakeAdmission(), FakeClock()), queue
    ).execute("Title", context)
    assert queue.batches == [candidates[:7]] and result.movies == candidates[:7]


async def test_empty_result_offers_nothing(context: GuestContext) -> None:
    queue = FakeMoviesQueue()
    result = await SearchMovies(
        FakeMovieCatalog(()), AdmittingGate(FakeAdmission(), FakeClock()), queue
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
        FakeMovieCatalog(candidates), AdmittingGate(FakeAdmission(), FakeClock()), queue
    ).execute("Title", context)
    assert result.movies == candidates


async def test_movie_search_admits_through_gate(context: GuestContext) -> None:
    admission = FakeAdmission()
    gate = AdmittingGate(admission)
    result = await SearchMovies(
        FakeMovieCatalog((sample_movie(),)), gate, FakeMoviesQueue()
    ).execute("Title", context)
    assert gate.runs == 1
    assert admission.budgets == ["people_provider"]
    assert len(result.movies) == 1


async def test_gate_quota_keeps_its_category_and_skips_catalog(
    context: GuestContext,
) -> None:
    catalog = FakeMovieCatalog()
    gate = AdmittingGate(FakeAdmission(error=SearchFailed("quota")))
    with pytest.raises(SearchFailed, match="quota"):
        await SearchMovies(catalog, gate, FakeMoviesQueue()).execute("T", context)
    assert catalog.queries == []


async def test_catalog_failure_is_still_provider(context: GuestContext) -> None:
    catalog = FakeMovieCatalog(error=SearchThrottled(None))
    gate = AdmittingGate(FakeAdmission())
    with pytest.raises(SearchFailed) as raised:
        await SearchMovies(catalog, gate, FakeMoviesQueue()).execute("T", context)
    assert raised.value.category == "provider"
    assert type(raised.value) is SearchFailed
    assert raised.value.__cause__ is None


async def test_typed_search_waits_through_cooldown_then_times_out_uncharged(
    context: GuestContext,
) -> None:
    admission = RecordingAdmission()
    dispatch = ProviderDispatch(admission, ControlledHydrationClock())
    dispatch.observe_throttle(SearchThrottled(None))
    catalog = FakeMovieCatalog((sample_movie(),))
    search = SearchMovies(catalog, dispatch, FakeMoviesQueue())
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await search.execute("T", context)
    assert admission.charged_contexts == []
    assert catalog.queries == []


async def test_search_movies_passes_guest_context_to_gate(
    context: GuestContext,
) -> None:
    gate = RecordingGate()
    await SearchMovies(
        FakeMovieCatalog((sample_movie(1),)), gate, FakeMoviesQueue()
    ).execute("About Time", context)
    assert gate.contexts == [context]
