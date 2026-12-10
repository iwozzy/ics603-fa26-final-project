from collections.abc import Sequence

import pytest

from lumiere.application.ports.embeddings import Embedding
from lumiere.application.query_embeddings import (
    CachedQueryEmbedder,
    QueryEmbeddingEvent,
)


class CountingEmbedder:
    def __init__(self, *, fail_first: bool = False) -> None:
        self.queries: list[str] = []
        self._fail_first = fail_first

    async def embed_query(self, text: str) -> Embedding:
        self.queries.append(text)
        if self._fail_first and len(self.queries) == 1:
            raise RuntimeError("provider down")
        return (float(len(self.queries)), 0.0)

    async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        raise AssertionError("query cache must not embed documents")


async def test_repeat_query_calls_model_once() -> None:
    model = CountingEmbedder()
    cache = CachedQueryEmbedder(model)
    first = await cache.embed("alien")
    assert await cache.embed("alien") == first == (1.0, 0.0)
    assert model.queries == ["alien"]


async def test_bound_evicts_least_recently_used() -> None:
    model = CountingEmbedder()
    cache = CachedQueryEmbedder(model, max_entries=2)
    for query in ("a", "b", "a", "c"):
        await cache.embed(query)
    assert model.queries == ["a", "b", "c"]
    await cache.embed("a")
    assert model.queries == ["a", "b", "c"]
    await cache.embed("b")
    assert model.queries == ["a", "b", "c", "b"]


async def test_failure_is_not_cached() -> None:
    model = CountingEmbedder(fail_first=True)
    cache = CachedQueryEmbedder(model)
    with pytest.raises(RuntimeError):
        await cache.embed("alien")
    assert await cache.embed("alien") == (2.0, 0.0)
    assert model.queries == ["alien", "alien"]


async def test_key_is_exact_text() -> None:
    model = CountingEmbedder()
    cache = CachedQueryEmbedder(model)
    await cache.embed("Alien")
    await cache.embed("alien")
    assert model.queries == ["Alien", "alien"]


async def test_report_receives_hit_and_miss() -> None:
    events: list[QueryEmbeddingEvent] = []

    def report(event: QueryEmbeddingEvent) -> None:
        events.append(event)
        raise RuntimeError("telemetry down")

    cache = CachedQueryEmbedder(CountingEmbedder(), report=report)
    assert await cache.embed("alien") == (1.0, 0.0)
    assert await cache.embed("alien") == (1.0, 0.0)
    assert [event.hit for event in events] == [False, True]
    assert all(event.duration_ms >= 0 for event in events)


@pytest.mark.parametrize("max_entries", [0, -1])
def test_max_entries_must_be_positive(max_entries: int) -> None:
    with pytest.raises(ValueError):
        CachedQueryEmbedder(CountingEmbedder(), max_entries=max_entries)
