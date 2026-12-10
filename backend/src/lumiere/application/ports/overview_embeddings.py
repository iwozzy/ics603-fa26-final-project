from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from types import TracebackType
from typing import Literal, Protocol, Self

from lumiere.application.ports.embeddings import Embedding

MAX_OVERVIEWS_PER_PASS = 2048
# Roughly 150k tokens: half of the provider's per-request token limit.
MAX_OVERVIEW_CHARACTERS_PER_PASS = 600_000


@dataclass(frozen=True)
class PendingOverview:
    movie_id: int
    overview: str


class OverviewEmbeddingRepository(Protocol):
    async def pending(
        self, limit: int, character_budget: int
    ) -> list[PendingOverview]: ...

    async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int:
        """Write vectors for rows that still have none; return rows written."""
        ...


class OverviewEmbeddingUnitOfWork(Protocol):
    overviews: OverviewEmbeddingRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...


type OverviewEmbeddingUnitOfWorkFactory = Callable[[], OverviewEmbeddingUnitOfWork]


@dataclass
class EmbeddingPassObservation:
    """Filled in while a pass runs; final when the pass's observation exits."""

    outcome: Literal["succeeded", "empty", "failed", "cancelled"] = "failed"
    pending: int = 0
    embedded: int = 0
    duration_ms: int = 0


type ObserveEmbeddingPass = Callable[
    [EmbeddingPassObservation], AbstractContextManager[None]
]
