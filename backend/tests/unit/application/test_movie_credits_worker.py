import asyncio
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Self, override

from lumiere.application.movie_credits_worker import MovieCreditsWorker
from lumiere.application.ports.movie_credits import (
    MOVIES_PER_BATCH,
    STRIKE_LIMIT,
    MovieCreditsBatchObservation,
    MovieCreditsPassObservation,
    ObserveMovieCreditsBatch,
)
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import HydrationFailed, HydrationThrottled, SearchFailed
from lumiere.domain.movie_credits import HydratedMovie
from tests.fakes.embeddings import recording
from tests.fakes.gate import RecordingGate
from tests.fakes.hydration import ControlledHydrationClock
from tests.fakes.movie_credits import (
    MemoryMovieCredits,
    ScriptedMovieCreditsCatalog,
    pending_movies,
)


class ClosedGate:
    """The gate after shutdown: every start is refused."""

    def __init__(self) -> None:
        self.runs = 0

    def cooling_down(self) -> bool:
        return False

    async def run[T](
        self, context: GuestContext | None, operation: Callable[[], Awaitable[T]]
    ) -> T:
        self.runs += 1
        raise ProviderGateClosed


class Harness:
    def __init__(
        self,
        count: int = 0,
        *,
        gate: RecordingGate | ClosedGate | None = None,
        transaction_timeout: float = 5,
        write_timeout: float = 30,
        observe_batch: ObserveMovieCreditsBatch | None = None,
    ) -> None:
        self.clock = ControlledHydrationClock()
        self.store = MemoryMovieCredits(pending_movies(count))
        self.catalog = ScriptedMovieCreditsCatalog(self.clock)
        self.gate = gate or RecordingGate()
        self.events: list[MovieCreditsPassObservation] = []
        self.batches: list[MovieCreditsBatchObservation] = []
        self.worker = MovieCreditsWorker(
            self.store,
            self.catalog,
            self.gate,
            self.clock,
            transaction_timeout=transaction_timeout,
            write_timeout=write_timeout,
            observe=recording(self.events),
            observe_batch=observe_batch or recording(self.batches),
        )

    async def run(self) -> MovieCreditsPassObservation:
        """Request one run and drive the clock until it is observed."""
        count = len(self.events) + 1
        self.worker.request()
        for _ in range(200):
            for _ in range(20):
                await asyncio.sleep(0)
            if len(self.events) >= count:
                break
            await self.clock.advance(1)
        assert len(self.events) == count, "the run never finished"
        # Give a wrongly scheduled extra run the chance to show up.
        for _ in range(20):
            await asyncio.sleep(0)
        assert len(self.events) == count
        return self.events[-1]

    async def run_in_real_time(self) -> MovieCreditsPassObservation:
        """Like run, for runs whose timeouts need real event-loop time."""
        count = len(self.events) + 1
        self.worker.request()
        async with asyncio.timeout(2):
            while len(self.events) < count:
                await asyncio.sleep(0.005)
                await self.clock.advance(1)
        return self.events[-1]

    async def __aenter__(self) -> Self:
        self.worker.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await asyncio.wait_for(self.worker.close(), 1)


def temporary() -> HydrationFailed:
    return HydrationFailed("provider_status")


def written(store: MemoryMovieCredits) -> list[list[int]]:
    return [hydrated for hydrated, _ in store.writes]


def stamped(store: MemoryMovieCredits) -> list[list[int]]:
    return [stamp_only for _, stamp_only in store.writes]


async def test_run_continues_while_batches_are_full_and_stops_on_empty() -> None:
    async with Harness(23) as h:
        event = await h.run()
    assert [len(batch) for batch in written(h.store)] == [10, 10, 3]
    assert (event.outcome, event.batches, event.hydrated) == ("succeeded", 3, 23)
    assert (event.people, event.credits) == (23, 23)
    # A short batch ends the run without another select.
    assert len(h.store.selects) == 3


async def test_first_empty_select_is_empty_outcome() -> None:
    async with Harness(0) as h:
        event = await h.run()
    assert (event.outcome, event.batches) == ("empty", 0)
    assert h.store.write_attempts == []


async def test_full_last_batch_selects_again_and_succeeds() -> None:
    async with Harness(10) as h:
        event = await h.run()
    assert (event.outcome, event.batches, event.hydrated) == ("succeeded", 1, 10)
    assert len(h.store.selects) == 2


async def test_gate_receives_no_guest_context() -> None:
    async with Harness(3) as h:
        await h.run()
    assert isinstance(h.gate, RecordingGate)
    assert h.gate.contexts == [None, None, None]


async def test_retryable_failure_retried_then_succeeds() -> None:
    async with Harness(1) as h:
        h.catalog.script[1001] = [HydrationThrottled(None)]
        event = await h.run()
    (first_id, first_at), (second_id, second_at) = h.catalog.calls
    assert (first_id, second_id) == (1001, 1001)
    assert second_at - first_at == 1.0
    assert written(h.store) == [[1001]]
    assert (event.outcome, event.hydrated, event.temporary_failures) == (
        "succeeded",
        1,
        0,
    )


class HangsOnceCatalog(ScriptedMovieCreditsCatalog):
    @override
    async def fetch(self, provider_id: int) -> HydratedMovie:
        if not self.calls:
            self.calls.append((provider_id, 0.0))
            await asyncio.Event().wait()
        return await super().fetch(provider_id)


async def test_attempt_timeout_is_retryable() -> None:
    h = Harness(1)
    catalog = HangsOnceCatalog(h.clock)
    h.worker = MovieCreditsWorker(
        h.store,
        catalog,
        h.gate,
        h.clock,
        attempt_timeout=0.01,
        observe=recording(h.events),
    )
    async with h:
        h.worker.request()
        await asyncio.sleep(0.05)  # The attempt timeout runs on the event loop's clock.
        await h.clock.advance(1)  # The retry delay runs on the hydration clock.
        for _ in range(50):
            await asyncio.sleep(0)
    assert [provider_id for provider_id, _ in catalog.calls] == [1001, 1001]
    assert [(e.outcome, e.hydrated) for e in h.events] == [("succeeded", 1)]


async def test_permanent_failure_is_stamped_and_run_continues() -> None:
    async with Harness(12) as h:
        h.catalog.always[1003] = HydrationFailed("provider_not_found")
        event = await h.run()
    assert stamped(h.store) == [[1003], []]
    assert 1003 not in written(h.store)[0]
    assert (event.outcome, event.batches, event.hydrated) == ("succeeded", 2, 11)
    assert event.permanent_failures == 1


async def test_non_retryable_non_permanent_is_temporary_without_retry() -> None:
    async with Harness(10) as h:
        h.catalog.always[1004] = temporary()
        event = await h.run()
    assert len([call for call in h.catalog.calls if call[0] == 1004]) == 1
    assert stamped(h.store) == [[]]
    assert 1004 not in written(h.store)[0]
    assert (event.outcome, event.temporary_failures, event.hydrated) == (
        "stopped",
        1,
        9,
    )


async def test_temporary_failure_stops_after_writing_the_rest() -> None:
    async with Harness(15) as h:
        h.catalog.always[1002] = HydrationFailed("provider_transport", retryable=True)
        event = await h.run()
    assert len([call for call in h.catalog.calls if call[0] == 1002]) == 3
    assert len(h.store.writes) == 1
    assert sorted(written(h.store)[0]) == [1001, *range(1003, 1011)]
    assert stamped(h.store) == [[]]
    assert (event.outcome, event.batches) == ("stopped", 1)


async def test_unexpected_catalog_error_is_temporary() -> None:
    async with Harness(2) as h:
        h.catalog.always[1001] = RuntimeError("synthetic")
        event = await h.run()
    assert written(h.store) == [[1002]]
    assert (event.outcome, event.temporary_failures) == ("stopped", 1)


async def test_third_consecutive_strike_stamps_movie() -> None:
    async with Harness(30) as h:
        h.catalog.always[1001] = temporary()
        first = await h.run()
        second = await h.run()
        third = await h.run()
    assert (first.outcome, second.outcome) == ("stopped", "stopped")
    assert stamped(h.store)[:2] == [[], []]
    assert stamped(h.store)[2] == [1001]
    assert (third.outcome, third.struck_out, third.batches) == ("succeeded", 1, 2)
    assert h.store.fresh == {movie.provider_id for movie in h.store.movies}


async def run_with_neighbour(h: Harness) -> MovieCreditsPassObservation:
    """A run where movie 1002 succeeds beside 1001, so 1001's failures strike."""
    h.store.stale(1002)
    return await h.run()


async def test_success_clears_strikes() -> None:
    async with Harness(2) as h:
        h.catalog.script[1001] = [temporary()]
        await run_with_neighbour(h)
        assert [1001 in batch for batch in written(h.store)] == [False]
        await run_with_neighbour(h)
        assert 1001 in written(h.store)[-1]
        h.store.stale(1001)
        h.catalog.script[1001] = [temporary(), temporary()]
        await run_with_neighbour(h)
        fourth = await run_with_neighbour(h)
    assert (fourth.outcome, fourth.struck_out) == ("stopped", 0)
    assert all(stamp == [] for stamp in stamped(h.store))


async def test_permanent_failure_clears_strikes() -> None:
    async with Harness(2) as h:
        h.catalog.script[1001] = [temporary(), HydrationFailed("provider_response")]
        await run_with_neighbour(h)
        await run_with_neighbour(h)
        assert stamped(h.store)[-1] == [1001]
        h.store.stale(1001)
        h.catalog.script[1001] = [temporary()]
        third = await run_with_neighbour(h)
    assert (third.outcome, third.struck_out) == ("stopped", 0)


async def test_provider_wide_temporary_failure_never_strikes() -> None:
    async with Harness(10) as h:
        for movie in h.store.movies:
            h.catalog.always[movie.provider_id] = HydrationFailed("provider_status")
        events = [await h.run() for _ in range(5)]
    assert [event.outcome for event in events] == ["stopped"] * 5
    assert h.store.write_attempts == []
    assert h.worker._strikes == {}


async def test_full_batch_without_success_stops_after_stamping() -> None:
    async with Harness(25) as h:
        for movie in h.store.movies:
            h.catalog.always[movie.provider_id] = HydrationFailed("provider_not_found")
        event = await h.run()
    assert h.store.writes == [([], list(range(1001, 1011)))]
    assert (event.outcome, event.batches, event.permanent_failures) == (
        "stopped",
        1,
        10,
    )


def fail_unless_stamp_only(
    hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
) -> Exception | None:
    return RuntimeError("rejected") if hydrated else None


async def test_failed_write_strikes_every_movie_and_ends_stamp_only() -> None:
    async with Harness(10) as h:
        h.store.write_error = fail_unless_stamp_only
        first = await h.run()
        assert len(h.store.write_attempts) == 3
        second = await h.run()
        assert len(h.store.write_attempts) == 6
        assert h.store.writes == []
        third = await h.run()
    assert (first.outcome, second.outcome) == ("stopped", "stopped")
    all_ids = list(range(1001, 1011))
    assert h.store.writes == [([], all_ids)]
    assert (third.outcome, third.struck_out) == ("succeeded", 10)
    assert h.store.fresh == set(all_ids)


async def test_write_retries_then_succeeds() -> None:
    failures = [RuntimeError("flaky"), RuntimeError("flaky")]

    def flaky(
        hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
    ) -> Exception | None:
        return failures.pop(0) if failures else None

    async with Harness(2) as h:
        h.store.write_error = flaky
        event = await h.run()
    assert len(h.store.write_attempts) == 3
    assert (event.outcome, event.hydrated) == ("succeeded", 2)


async def test_strike_map_is_bounded() -> None:
    async with Harness(40) as h:
        for movie in h.store.movies:
            if movie.provider_id % 10:  # One success per batch makes failures strike.
                h.catalog.always[movie.provider_id] = temporary()
        for _ in range(4):
            await h.run()
            # Another writer refreshes this batch, so the next run fails new movies.
            h.store.fresh.update(h.store.selects[-1])
    assert len(h.catalog.calls) == 40
    assert len(h.worker._strikes) == MOVIES_PER_BATCH * STRIKE_LIMIT


async def test_select_failure_is_failed_outcome_and_loop_survives() -> None:
    async with Harness(2) as h:
        h.store.read_error = RuntimeError("storage down")
        failed = await h.run()
        h.store.read_error = None
        recovered = await h.run()
    assert failed.outcome == "failed"
    assert (recovered.outcome, recovered.hydrated) == ("succeeded", 2)


async def test_request_during_run_causes_exactly_one_more_run() -> None:
    async with Harness(1) as h:
        h.store.write_gate.clear()
        h.worker.request()
        await asyncio.wait_for(h.store.write_started.wait(), 1)
        h.worker.request()
        h.worker.request()
        h.store.write_gate.set()
        for _ in range(50):
            await asyncio.sleep(0)
    assert [event.outcome for event in h.events] == ["succeeded", "empty"]


async def test_shutdown_in_gate_is_cancelled_not_a_strike() -> None:
    gate = ClosedGate()
    async with Harness(3, gate=gate) as h:
        h.worker.request()
        for _ in range(50):
            await asyncio.sleep(0)
        assert [event.outcome for event in h.events] == ["cancelled"]
    event = h.events[0]
    assert (event.temporary_failures, event.permanent_failures) == (0, 0)
    assert h.store.write_attempts == []
    assert gate.runs >= 1
    assert h.worker._strikes == {}


async def test_close_cancels_in_flight_write() -> None:
    async with Harness(1) as h:
        h.store.write_gate.clear()
        h.worker.request()
        await asyncio.wait_for(h.store.write_started.wait(), 1)
    assert h.store.write_cancelled
    assert h.store.writes == []
    assert [event.outcome for event in h.events] == ["cancelled"]


async def test_write_slower_than_the_transaction_timeout_succeeds() -> None:
    async with Harness(2, transaction_timeout=0.01, write_timeout=1) as h:
        h.store.write_delay = 0.05
        event = await h.run_in_real_time()
    assert (event.outcome, event.hydrated, event.write_failures) == ("succeeded", 2, 0)
    assert event.write_failure is None


async def test_write_timeout_is_recorded() -> None:
    async with Harness(2, write_timeout=0.01) as h:
        h.store.write_delay = 1
        event = await h.run_in_real_time()
    assert (event.outcome, event.write_failures, event.write_failure) == (
        "stopped",
        3,
        "timeout",
    )


async def test_storage_write_failure_is_recorded() -> None:
    async with Harness(2) as h:
        h.store.write_error = lambda hydrated, stamp_only: SearchFailed("storage")
        event = await h.run()
    assert (event.outcome, event.write_failures, event.write_failure) == (
        "stopped",
        3,
        "storage",
    )


async def test_unexpected_write_failure_is_internal() -> None:
    async with Harness(2) as h:
        h.store.write_error = lambda hydrated, stamp_only: RuntimeError("synthetic")
        event = await h.run()
    assert (event.write_failures, event.write_failure) == (3, "internal")


async def test_retried_write_failures_are_counted_on_success() -> None:
    failures = [SearchFailed("storage")]

    def flaky(
        hydrated: Sequence[HydratedMovie], stamp_only: Sequence[int]
    ) -> Exception | None:
        return failures.pop(0) if failures else None

    async with Harness(2) as h:
        h.store.write_error = flaky
        event = await h.run()
    assert (event.outcome, event.write_failures, event.write_failure) == (
        "succeeded",
        1,
        "storage",
    )


def batch_counts(batch: MovieCreditsBatchObservation) -> tuple[object, ...]:
    return (
        batch.outcome,
        batch.movies,
        batch.hydrated,
        batch.permanent_failures,
        batch.temporary_failures,
        batch.people,
        batch.credits,
    )


async def test_each_batch_is_observed_with_its_own_counts() -> None:
    async with Harness(23) as h:
        h.catalog.always[1012] = HydrationFailed("provider_not_found")
        run = await h.run()
    assert [batch_counts(batch) for batch in h.batches] == [
        ("written", 10, 10, 0, 0, 10, 10),
        ("written", 10, 9, 1, 0, 9, 9),
        ("written", 3, 3, 0, 0, 3, 3),
    ]
    assert (run.outcome, run.batches, run.hydrated, run.permanent_failures) == (
        "succeeded",
        3,
        22,
        1,
    )
    assert (run.people, run.credits) == (22, 22)


async def test_final_empty_select_is_an_empty_batch() -> None:
    async with Harness(10) as h:
        run = await h.run()
    assert [batch_counts(batch) for batch in h.batches] == [
        ("written", 10, 10, 0, 0, 10, 10),
        ("empty", 0, 0, 0, 0, 0, 0),
    ]
    assert (run.outcome, run.batches) == ("succeeded", 1)


async def test_batch_observation_encloses_select_fetch_and_write() -> None:
    seen: list[tuple[str, int, int, int]] = []
    h: Harness

    @contextmanager
    def observe(batch: MovieCreditsBatchObservation) -> Iterator[None]:
        seen.append(
            ("enter", len(h.store.selects), len(h.catalog.calls), len(h.store.writes))
        )
        yield
        seen.append(
            ("exit", len(h.store.selects), len(h.catalog.calls), len(h.store.writes))
        )

    h = Harness(2, observe_batch=observe)
    async with h:
        await h.run()
    assert seen == [("enter", 0, 0, 0), ("exit", 1, 2, 1)]


async def test_failed_write_batch_is_unwritten_with_its_failure() -> None:
    async with Harness(2) as h:
        h.store.write_error = lambda hydrated, stamp_only: SearchFailed("storage")
        run = await h.run()
    (batch,) = h.batches
    assert (batch.outcome, batch.movies, batch.hydrated) == ("unwritten", 2, 0)
    assert (batch.write_failures, batch.write_failure) == (3, "storage")
    assert (run.write_failures, run.write_failure) == (3, "storage")


async def test_batch_with_only_temporary_failures_is_unwritten() -> None:
    async with Harness(2) as h:
        for movie in h.store.movies:
            h.catalog.always[movie.provider_id] = temporary()
        await h.run()
    assert [batch_counts(batch) for batch in h.batches] == [
        ("unwritten", 2, 0, 0, 2, 0, 0)
    ]


async def test_select_failure_is_a_failed_batch() -> None:
    async with Harness(2) as h:
        h.store.read_error = RuntimeError("storage down")
        run = await h.run()
    assert [batch.outcome for batch in h.batches] == ["failed"]
    assert run.outcome == "failed"


async def test_close_during_write_is_a_cancelled_batch() -> None:
    async with Harness(1) as h:
        h.store.write_gate.clear()
        h.worker.request()
        await asyncio.wait_for(h.store.write_started.wait(), 1)
    assert [batch.outcome for batch in h.batches] == ["cancelled"]


async def test_batch_records_phase_durations() -> None:
    async with Harness(2) as h:
        h.store.write_delay = 0.05
        await h.run_in_real_time()
    (batch,) = h.batches
    assert batch.write_ms >= 50
    assert batch.duration_ms >= batch.write_ms
    assert batch.select_ms >= 0 and batch.fetch_ms >= 0
