import asyncio
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from types import TracebackType
from typing import Self

from lumiere.adapters.outbound.clients.embeddings import (
    PydanticAITextEmbedder,
    build_text_embedder,
)
from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
from lumiere.application.ports.embeddings import Embedding
from lumiere.application.ports.overview_embeddings import (
    EmbeddingPassObservation,
    OverviewEmbeddingRepository,
    PendingOverview,
)


def synthetic_text_embedder() -> PydanticAITextEmbedder:
    """A real adapter pointed at an unroutable gateway, for lifecycle wiring only."""
    return build_text_embedder(
        "synthetic-embedding-model", "http://gateway.test/v1", "synthetic"
    )


class MemoryOverviewEmbeddings:
    """Overview store and unit-of-work factory for worker lifecycle tests."""

    def __init__(self, rows: Sequence[PendingOverview] = ()) -> None:
        self.rows = list(rows)
        self.stored: list[tuple[int, Embedding]] = []

    def __call__(self) -> "MemoryOverviewUnitOfWork":
        return MemoryOverviewUnitOfWork(self)

    async def pending(self, limit: int, character_budget: int) -> list[PendingOverview]:
        return list(self.rows)

    async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int:
        self.stored.extend(embeddings)
        return len(embeddings)


class MemoryOverviewUnitOfWork:
    def __init__(self, store: MemoryOverviewEmbeddings) -> None:
        self.overviews: OverviewEmbeddingRepository = store

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass

    async def commit(self) -> None:
        pass

    async def rollback(self) -> None:
        pass


class BlockingEmbedder:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cancelled = False

    async def embed_query(self, text: str) -> Embedding:
        raise AssertionError("the worker embeds documents only")

    async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        self.started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        raise AssertionError("unreachable")


def recording[O](
    observations: list[O], log: list[str] | None = None
) -> Callable[[O], AbstractContextManager[None]]:
    """An observer keeping each observation once its work has finished."""

    @contextmanager
    def observe(observation: O) -> Iterator[None]:
        if log is not None:
            log.append("observe")
        try:
            yield
        finally:
            if log is not None:
                log.append("observed")
            observations.append(observation)

    return observe


def idle_embedding_worker(
    observe: Callable[[EmbeddingPassObservation], AbstractContextManager[None]]
    | None = None,
) -> OverviewEmbeddingWorker:
    """A worker with nothing to embed: every pass is empty."""
    return OverviewEmbeddingWorker(
        MemoryOverviewEmbeddings(), BlockingEmbedder(), observe=observe
    )
