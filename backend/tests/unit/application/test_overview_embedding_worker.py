import asyncio
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from types import TracebackType
from typing import Self

import pytest

from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
from lumiere.application.ports.embeddings import Embedding
from lumiere.application.ports.overview_embeddings import (
    EmbeddingPassObservation,
    OverviewEmbeddingRepository,
    PendingOverview,
)
from tests.fakes.embeddings import recording

VECTOR = (0.5, 0.5)


class FakeOverviews:
    def __init__(self, log: list[str], rows: list[PendingOverview]) -> None:
        self.log = log
        self.rows = rows
        self.fail_read = False
        self.fail_write = False
        self.stored: list[list[tuple[int, Embedding]]] = []

    async def pending(self, limit: int, character_budget: int) -> list[PendingOverview]:
        self.log.append(f"pending({limit},{character_budget})")
        if self.fail_read:
            raise RuntimeError("storage down")
        return list(self.rows)

    async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int:
        self.log.append("store")
        if self.fail_write:
            raise RuntimeError("storage down")
        self.stored.append(list(embeddings))
        return len(embeddings)


class FakeUnitOfWork:
    def __init__(self, overviews: FakeOverviews) -> None:
        self.overviews: OverviewEmbeddingRepository = overviews
        self.log = overviews.log

    async def __aenter__(self) -> Self:
        self.log.append("open")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.log.append("close")

    async def commit(self) -> None:
        self.log.append("commit")

    async def rollback(self) -> None:
        self.log.append("rollback")


class GatedEmbedder:
    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.calls: list[list[str]] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.started = asyncio.Event()
        self.error: Exception | None = None
        self.delay = 0.0

    async def embed_query(self, text: str) -> Embedding:
        raise AssertionError("the worker embeds documents only")

    async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        self.log.append("embed")
        self.calls.append(list(texts))
        self.started.set()
        await self.gate.wait()
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return [VECTOR for _ in texts]


class Harness:
    def __init__(
        self, rows: list[PendingOverview] | None = None, *, embed_timeout: float = 1
    ) -> None:
        self.log: list[str] = []
        self.overviews = FakeOverviews(
            self.log,
            rows
            if rows is not None
            else [PendingOverview(1, "First overview"), PendingOverview(4, "Second")],
        )
        self.embedder = GatedEmbedder(self.log)
        self.events: list[EmbeddingPassObservation] = []
        self.worker = OverviewEmbeddingWorker(
            lambda: FakeUnitOfWork(self.overviews),
            self.embedder,
            embed_timeout=embed_timeout,
            transaction_timeout=1,
            observe=recording(self.events),
        )

    async def passes(self, count: int) -> list[EmbeddingPassObservation]:
        async def reached() -> None:
            while len(self.events) < count:
                await asyncio.sleep(0)

        await asyncio.wait_for(reached(), 1)
        # Give a wrongly scheduled extra pass the chance to show up.
        for _ in range(20):
            await asyncio.sleep(0)
        return self.events


async def test_request_before_start_runs_one_pass() -> None:
    harness = Harness()
    harness.worker.request()
    harness.worker.start()
    try:
        events = await harness.passes(1)
        assert [event.outcome for event in events] == ["succeeded"]
        assert len(harness.embedder.calls) == 1
    finally:
        await harness.worker.close()


async def test_trigger_during_pass_runs_exactly_one_more_pass() -> None:
    harness = Harness()
    harness.embedder.gate.clear()
    harness.worker.start()
    try:
        harness.worker.request()
        await asyncio.wait_for(harness.embedder.started.wait(), 1)
        for _ in range(3):
            harness.worker.request()
        harness.embedder.gate.set()
        events = await harness.passes(2)
        assert len(events) == 2
        assert len(harness.embedder.calls) == 2
    finally:
        await harness.worker.close()


async def test_pass_reads_then_embeds_once_then_writes_in_separate_transactions() -> (
    None
):
    harness = Harness()
    harness.worker.start()
    try:
        harness.worker.request()
        [event] = await harness.passes(1)
    finally:
        await harness.worker.close()
    assert harness.log == [
        "open",
        "pending(2048,600000)",
        "close",
        "embed",
        "open",
        "store",
        "commit",
        "close",
    ]
    assert harness.embedder.calls == [["First overview", "Second"]]
    assert harness.overviews.stored == [[(1, VECTOR), (4, VECTOR)]]
    assert (event.outcome, event.pending, event.embedded) == ("succeeded", 2, 2)
    assert event.duration_ms >= 0


async def test_pending_is_called_with_2048_and_600000() -> None:
    harness = Harness([])
    harness.worker.start()
    try:
        harness.worker.request()
        await harness.passes(1)
    finally:
        await harness.worker.close()
    assert "pending(2048,600000)" in harness.log


async def test_empty_pending_skips_embedder_and_write() -> None:
    harness = Harness([])
    harness.worker.start()
    try:
        harness.worker.request()
        [event] = await harness.passes(1)
    finally:
        await harness.worker.close()
    assert harness.log == ["open", "pending(2048,600000)", "close"]
    assert harness.embedder.calls == []
    assert (event.outcome, event.pending, event.embedded) == ("empty", 0, 0)


@pytest.mark.parametrize("step", ["read", "embed", "embed_timeout", "write"])
async def test_failure_in_any_step_ends_pass_and_loop_survives(step: str) -> None:
    harness = Harness(embed_timeout=0.01)
    match step:
        case "read":
            harness.overviews.fail_read = True
        case "embed":
            harness.embedder.error = RuntimeError("provider down")
        case "embed_timeout":
            harness.embedder.delay = 1
        case "write":
            harness.overviews.fail_write = True
    harness.worker.start()
    try:
        harness.worker.request()
        events = await harness.passes(1)
        assert [event.outcome for event in events] == ["failed"]
        assert "commit" not in harness.log
        await asyncio.sleep(0.05)
        assert len(harness.events) == 1, "a failed pass must not retry by itself"

        harness.overviews.fail_read = harness.overviews.fail_write = False
        harness.embedder.error = None
        harness.embedder.delay = 0
        harness.worker.request()
        events = await harness.passes(2)
        assert [event.outcome for event in events] == ["failed", "succeeded"]
        assert harness.log.count("commit") == 1
    finally:
        await harness.worker.close()


async def test_full_pass_does_not_self_trigger() -> None:
    rows = [PendingOverview(number, "overview") for number in range(1, 2049)]
    harness = Harness(rows)
    harness.worker.start()
    try:
        harness.worker.request()
        await harness.passes(1)
        await asyncio.sleep(0.05)
        assert len(harness.events) == 1
        assert harness.events[0].embedded == 2048
    finally:
        await harness.worker.close()


async def test_close_cancels_pass_and_later_request_is_noop() -> None:
    harness = Harness()
    harness.embedder.gate.clear()
    harness.worker.start()
    harness.worker.request()
    await asyncio.wait_for(harness.embedder.started.wait(), 1)
    await asyncio.wait_for(harness.worker.close(), 1)
    assert "store" not in harness.log and "commit" not in harness.log
    assert [event.outcome for event in harness.events] == ["cancelled"]
    harness.worker.request()
    harness.embedder.gate.set()
    await asyncio.sleep(0.05)
    assert len(harness.embedder.calls) == 1
    await harness.worker.close()


@pytest.mark.parametrize("failing", ["enter", "exit"])
async def test_observer_errors_do_not_break_loop(failing: str) -> None:
    harness = Harness()
    calls: list[EmbeddingPassObservation] = []

    @contextmanager
    def explode(observation: EmbeddingPassObservation) -> Iterator[None]:
        if failing == "enter":
            calls.append(observation)
            harness.events.append(observation)
            raise RuntimeError("telemetry down")
        yield
        calls.append(observation)
        harness.events.append(observation)
        raise RuntimeError("telemetry down")

    harness.worker = OverviewEmbeddingWorker(
        lambda: FakeUnitOfWork(harness.overviews),
        harness.embedder,
        observe=explode,
    )
    harness.worker.start()
    try:
        harness.worker.request()
        await harness.passes(1)
        harness.worker.request()
        await harness.passes(2)
        assert len(harness.overviews.stored) == 2
        if failing == "exit":
            assert [event.outcome for event in calls] == ["succeeded", "succeeded"]
    finally:
        await harness.worker.close()


async def test_observation_encloses_the_whole_pass() -> None:
    harness = Harness()
    harness.worker = OverviewEmbeddingWorker(
        lambda: FakeUnitOfWork(harness.overviews),
        harness.embedder,
        observe=recording(harness.events, harness.log),
    )
    harness.worker.start()
    try:
        harness.worker.request()
        [event] = await harness.passes(1)
        assert harness.log[0] == "observe"
        assert harness.log[-1] == "observed"
        assert event.outcome == "succeeded"
        assert (event.pending, event.embedded) == (2, 2)
        assert event.duration_ms >= 0
    finally:
        await harness.worker.close()
