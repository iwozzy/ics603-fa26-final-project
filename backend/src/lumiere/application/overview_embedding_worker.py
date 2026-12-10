"""Background worker that embeds the overviews of timeline-visible movies."""

import asyncio
from time import monotonic

from lumiere.application.observation import observed
from lumiere.application.ports.embeddings import TextEmbedder
from lumiere.application.ports.overview_embeddings import (
    MAX_OVERVIEW_CHARACTERS_PER_PASS,
    MAX_OVERVIEWS_PER_PASS,
    EmbeddingPassObservation,
    ObserveEmbeddingPass,
    OverviewEmbeddingUnitOfWorkFactory,
)
from lumiere.domain.errors import EmbeddingFailed


class OverviewEmbeddingWorker:
    """One "run requested" flag drives one loop.

    A request during a pass sets the flag again, so exactly one more pass
    follows. A failed pass is not retried until the next request, and a pass
    that hits a cap does not request another.
    """

    def __init__(
        self,
        factory: OverviewEmbeddingUnitOfWorkFactory,
        embedder: TextEmbedder,
        *,
        embed_timeout: float = 30,
        transaction_timeout: float = 5,
        observe: ObserveEmbeddingPass | None = None,
    ) -> None:
        self.factory = factory
        self._embedder = embedder
        self._embed_timeout = embed_timeout
        self._transaction_timeout = transaction_timeout
        self._observe = observe
        self._requested = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._closed = False

    def request(self) -> None:
        if not self._closed:
            self._requested.set()

    def start(self) -> None:
        if self._task is not None or self._closed:
            raise RuntimeError("overview embedding worker already started or closed")
        self._task = asyncio.create_task(self._run(), name="overview-embeddings")

    async def close(self) -> None:
        self._closed = True
        if self._task is not None:
            # Cancelling mid-write discards the connection, which rolls back.
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            await self._requested.wait()
            self._requested.clear()
            await self._pass()

    async def _pass(self) -> None:
        # The observation encloses the pass, so its queries and provider call
        # are traced as its children.
        observation = EmbeddingPassObservation()
        started = monotonic()
        with observed(self._observe, observation):
            try:
                pending, embedded = await self._embed_pending()
                observation.pending, observation.embedded = pending, embedded
                observation.outcome = "succeeded" if pending else "empty"
            except asyncio.CancelledError:
                observation.outcome = "cancelled"
                raise
            except Exception:  # noqa: BLE001 — one failed pass cannot stop the loop
                observation.outcome = "failed"
            finally:
                observation.duration_ms = int((monotonic() - started) * 1000)

    async def _embed_pending(self) -> tuple[int, int]:
        async with asyncio.timeout(self._transaction_timeout):
            async with self.factory() as uow:
                rows = await uow.overviews.pending(
                    MAX_OVERVIEWS_PER_PASS, MAX_OVERVIEW_CHARACTERS_PER_PASS
                )
        if not rows:
            return 0, 0
        async with asyncio.timeout(self._embed_timeout):
            vectors = await self._embedder.embed_documents(
                [row.overview for row in rows]
            )
        if len(vectors) != len(rows):
            raise EmbeddingFailed("count_mismatch")
        async with asyncio.timeout(self._transaction_timeout):
            async with self.factory() as uow:
                embedded = await uow.overviews.store(
                    [
                        (row.movie_id, vector)
                        for row, vector in zip(rows, vectors, strict=True)
                    ]
                )
                await uow.commit()
        return len(rows), embedded
