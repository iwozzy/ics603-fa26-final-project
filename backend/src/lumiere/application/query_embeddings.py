import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from lumiere.application.observation import observed
from lumiere.application.ports.embeddings import Embedding, TextEmbedder


@dataclass
class QueryEmbeddingObservation:
    """Filled in while a lookup runs; final when its observation exits."""

    hit: bool = False
    duration_ms: int = 0


type ObserveQueryEmbedding = Callable[
    [QueryEmbeddingObservation], AbstractContextManager[None]
]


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
        observe: ObserveQueryEmbedding | None = None,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._embedder = embedder
        self._max_entries = max_entries
        self._observe = observe
        self._entries: OrderedDict[str, Embedding] = OrderedDict()

    async def embed(self, query: str) -> Embedding:
        # The observation encloses the lookup, so a miss's provider call is
        # traced as its child.
        observation = QueryEmbeddingObservation()
        started = time.monotonic()
        with observed(self._observe, observation):
            try:
                return await self._lookup(query, observation)
            finally:
                observation.duration_ms = round((time.monotonic() - started) * 1000)

    async def _lookup(
        self, query: str, observation: QueryEmbeddingObservation
    ) -> Embedding:
        cached = self._entries.get(query)
        if cached is not None:
            observation.hit = True
            self._entries.move_to_end(query)
            return cached
        vector = await self._embedder.embed_query(query)
        self._entries[query] = vector
        self._entries.move_to_end(query)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
        return vector
