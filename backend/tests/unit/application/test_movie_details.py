import asyncio
from datetime import date, datetime, timedelta
from uuid import UUID

import pytest

from lumiere.application.ports.movie_credits import StampOnly
from lumiere.application.ports.movie_details import MovieDetailsRead, StoredMovie
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.application.use_cases.movie_details import GetMovieDetails
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import (
    HydrationFailed,
    HydrationThrottled,
    MovieDetailsFailed,
    SearchFailed,
)
from lumiere.domain.movie_credits import (
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)
from lumiere.domain.movie_details import MovieCredit, MovieDetails, StoredCredit
from lumiere.domain.timeline import MAX_MOVIE_ID
from tests.fakes.gate import AdmittingGate
from tests.fakes.hydration import RecordingAdmission
from tests.fakes.movie_credits import ScriptedMovieCreditsCatalog
from tests.fakes.movie_details import RecordingMovieCreditsQueue, StubMovieDetails
from tests.fakes.search import FakeClock

CONTEXT = GuestContext(UUID(int=1), "synthetic-ip")
NOW = FakeClock().now()
PROVIDER_ID = 550
CREDIT = MovieCredit(
    17, "tmdb", 287, "Brad Pitt", None, "cast", "Ladybug", 0, "Acting", None
)
STORED_CREDIT = StoredCredit(CREDIT, row_id=1, provider_credit_id="c-287")
DETAILS = MovieDetails(5, "Bullet Train", "Assassins.", None, date(2022, 8, 3), None)
SERVED = MovieDetails(
    5, "Bullet Train", "Assassins.", None, date(2022, 8, 3), (CREDIT,)
)
# TMDB's answer: Brad Pitt's stored credit, renamed, plus a new director.
FETCHED = HydratedMovie(
    HydratedMovieDetails(
        PROVIDER_ID,
        "Bullet Train",
        None,
        None,
        None,
        date(2022, 8, 3),
        None,
        None,
        None,
        None,
    ),
    (CreditPerson(287, "Brad Pitt", None), CreditPerson(9, "David Leitch", None)),
    (
        HydratedCredit("c-287", 287, "cast", "Ladybug", "Acting", None, 0),
        HydratedCredit("c-9", 9, "crew", None, "Directing", "Director", None),
    ),
)
DIRECTOR = MovieCredit(
    None, "tmdb", 9, "David Leitch", None, "crew", None, None, "Directing", "Director"
)


class Harness:
    def __init__(self, hydrated_at: datetime | None = None) -> None:
        self.stub = StubMovieDetails(
            {5: StoredMovie(DETAILS, PROVIDER_ID, hydrated_at, (STORED_CREDIT,))}
        )
        self.admission = RecordingAdmission()
        self.gate = AdmittingGate(self.admission)
        self.catalog = ScriptedMovieCreditsCatalog()
        self.catalog.movies[PROVIDER_ID] = FETCHED
        self.queue = RecordingMovieCreditsQueue()
        self.use_case = GetMovieDetails(
            self.stub, self.catalog, self.gate, self.queue, FakeClock()
        )

    async def execute(self, include_credits: bool = True) -> MovieDetailsRead:
        return await self.use_case.execute(5, include_credits, CONTEXT)

    def assert_fallback(self, read: MovieDetailsRead, category: str) -> None:
        assert read.details == SERVED
        assert (read.source, read.fallback, read.cacheable) == (
            "fallback",
            category,
            False,
        )


def fresh() -> Harness:
    return Harness(NOW - timedelta(days=1))


@pytest.mark.parametrize("movie_id", [0, -1, MAX_MOVIE_ID + 1, True])
async def test_invalid_movie_id_fails_without_storage(movie_id: int) -> None:
    h = Harness()
    with pytest.raises(MovieDetailsFailed) as error:
        await h.use_case.execute(movie_id, True, CONTEXT)
    assert error.value.category == "invalid_request"
    assert h.stub.opened == 0 and h.stub.calls == []


async def test_missing_movie_is_not_found() -> None:
    h = Harness()
    with pytest.raises(MovieDetailsFailed) as error:
        await h.use_case.execute(6, True, CONTEXT)
    assert error.value.category == "not_found"
    assert h.gate.runs == 0


async def test_without_credits_never_calls_the_gate() -> None:
    h = Harness()
    read = await h.execute(include_credits=False)
    assert read.details == DETAILS
    assert (read.source, read.fallback, read.cacheable) == ("none", None, True)
    assert h.stub.calls == [(5, False)]
    assert h.stub.profiles == [CONTEXT.profile_id]
    assert h.gate.runs == 0 and h.catalog.calls == [] and h.queue.entries == []


async def test_fresh_stamp() -> None:
    h = fresh()
    read = await h.execute()
    assert read.details == SERVED
    assert (read.source, read.fallback, read.cacheable) == ("stored", None, True)
    assert h.stub.calls == [(5, True)]
    assert h.gate.runs == 0 and h.queue.entries == []


async def test_stamp_six_days_old_is_fresh() -> None:
    h = Harness(NOW - timedelta(days=6))
    assert (await h.execute()).source == "stored"
    assert h.gate.runs == 0


async def test_stamp_eight_days_old_is_stale() -> None:
    h = Harness(NOW - timedelta(days=8))
    assert (await h.execute()).source == "provider"
    assert h.catalog.calls == [(PROVIDER_ID, 0.0)]


async def test_stale_success() -> None:
    h = Harness()
    read = await h.execute()
    assert read.details.credits == (CREDIT, DIRECTOR)
    assert (read.source, read.fallback, read.cacheable) == ("provider", None, True)
    assert h.gate.runs == 1
    assert h.admission.charged_contexts == [CONTEXT]
    assert h.catalog.calls == [(PROVIDER_ID, 0.0)]
    assert h.queue.entries == [(FETCHED,)]
    assert h.stub.opened == 1


async def test_stale_cooling_down() -> None:
    h = Harness()
    h.gate.cooling = True
    h.assert_fallback(await h.execute(), "cooldown")
    assert h.gate.runs == 0 and h.catalog.calls == [] and h.queue.entries == []


async def test_stale_deadline() -> None:
    h = Harness()
    h.catalog.hold = asyncio.Event()
    h.use_case.provider_timeout = 0.01
    h.assert_fallback(await h.execute(), "deadline")
    assert h.gate.runs == 1 and h.queue.entries == []


async def test_stale_gate_closed() -> None:
    h = Harness()
    h.gate.error = ProviderGateClosed()
    h.assert_fallback(await h.execute(), "closed")
    assert h.catalog.calls == [] and h.queue.entries == []


@pytest.mark.parametrize("category", ["quota", "storage"])
async def test_stale_search_failed(category: str) -> None:
    h = Harness()
    h.gate.error = SearchFailed(category)
    h.assert_fallback(await h.execute(), category)
    assert h.catalog.calls == [] and h.queue.entries == []


@pytest.mark.parametrize(
    "category",
    [
        "provider_not_found",
        "provider_response",
        "provider_oversize",
        "provider_identity_mismatch",
        "provider_credit_conflict",
    ],
)
async def test_stale_permanent_failure(category: str) -> None:
    h = Harness()
    h.catalog.always[PROVIDER_ID] = HydrationFailed(category)
    h.assert_fallback(await h.execute(), category)
    assert h.admission.charged_contexts == [CONTEXT]
    assert h.queue.entries == [(StampOnly(PROVIDER_ID),)]


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (HydrationFailed("provider_status", retryable=True), "provider_status"),
        (HydrationFailed("provider_transport", retryable=True), "provider_transport"),
        (HydrationThrottled(30), "provider_throttled"),
    ],
)
async def test_stale_temporary_failure(error: HydrationFailed, category: str) -> None:
    h = Harness()
    h.catalog.always[PROVIDER_ID] = error
    h.assert_fallback(await h.execute(), category)
    assert len(h.catalog.calls) == 1  # one attempt, no retries
    assert h.queue.entries == []


async def test_stale_other_exception() -> None:
    h = Harness()
    h.catalog.always[PROVIDER_ID] = RuntimeError("SENTINEL")
    h.assert_fallback(await h.execute(), "internal")
    assert h.queue.entries == []


@pytest.mark.parametrize("failure", ["refused", "raised"])
async def test_enqueue_failure_still_serves(failure: str) -> None:
    h = Harness()
    if failure == "refused":
        h.queue.accept = False
    else:
        h.queue.error = RuntimeError("SENTINEL")
    read = await h.execute()
    assert read.source == "provider"
    assert read.details.credits == (CREDIT, DIRECTOR)


async def test_permanent_failure_enqueue_failure_still_serves() -> None:
    h = Harness()
    h.catalog.always[PROVIDER_ID] = HydrationFailed("provider_not_found")
    h.queue.error = RuntimeError("SENTINEL")
    h.assert_fallback(await h.execute(), "provider_not_found")


async def test_outside_cancellation_propagates() -> None:
    h = Harness()
    h.catalog.hold = asyncio.Event()
    task = asyncio.create_task(h.execute())
    async with asyncio.timeout(1):
        while not h.catalog.calls:
            await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert h.queue.entries == []


async def test_zero_kept_credits_serves_stored_and_enqueues() -> None:
    h = Harness()
    empty = HydratedMovie(FETCHED.details, (), ())
    h.catalog.movies[PROVIDER_ID] = empty
    read = await h.execute()
    assert read.details == SERVED
    assert read.source == "provider"
    assert h.queue.entries == [(empty,)]
