import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from lumiere.application.ports.embeddings import Embedding, TextEmbedder


@dataclass(frozen=True)
class QueryEmbeddingEvent:
    hit: bool
    duration_ms: int


class CachedQueryEmbedder:
    """Bounded LRU of query vectors keyed by the exact normalized query text.

    No expiry and no in-flight sharing: two concurrent misses may both call the
    model, and the later write wins. Failures are never cached.
    """

    def __init__(
        self,
        embedder: TextEmbedder,
        *,
        max_entries: int = 100,
        report: Callable[[QueryEmbeddingEvent], None] | None = None,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._embedder = embedder
        self._max_entries = max_entries
        self._report = report
        self._entries: OrderedDict[str, Embedding] = OrderedDict()

    async def embed(self, query: str) -> Embedding:
        started = time.monotonic()
        cached = self._entries.get(query)
        if cached is not None:
            self._entries.move_to_end(query)
            self._emit(hit=True, started=started)
            return cached
        vector = await self._embedder.embed_query(query)
        self._entries[query] = vector
        self._entries.move_to_end(query)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
        self._emit(hit=False, started=started)
        return vector

    def _emit(self, *, hit: bool, started: float) -> None:
        if self._report is None:
            return
        duration_ms = round((time.monotonic() - started) * 1000)
        try:
            self._report(QueryEmbeddingEvent(hit=hit, duration_ms=duration_ms))
        except Exception:  # noqa: BLE001, S110 — search is independent of telemetry
            pass
