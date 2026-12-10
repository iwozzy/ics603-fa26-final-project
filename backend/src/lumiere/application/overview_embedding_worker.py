"""Background worker that embeds the overviews of timeline-visible movies."""

import asyncio
from collections.abc import Callable
from time import monotonic
from typing import Literal

from lumiere.application.ports.embeddings import TextEmbedder
from lumiere.application.ports.overview_embeddings import (
    MAX_OVERVIEW_CHARACTERS_PER_PASS,
    MAX_OVERVIEWS_PER_PASS,
    EmbeddingPassEvent,
    OverviewEmbeddingUnitOfWorkFactory,
)
from lumiere.domain.errors import EmbeddingFailed

type Outcome = Literal["succeeded", "empty", "failed"]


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
        report: Callable[[EmbeddingPassEvent], None] | None = None,
    ) -> None:
        self._factory = factory
        self._embedder = embedder
        self._embed_timeout = embed_timeout
        self._transaction_timeout = transaction_timeout
        self._report = report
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
        started = monotonic()
        pending = embedded = 0
        outcome: Outcome
        try:
            pending, embedded = await self._embed_pending()
            outcome = "succeeded" if pending else "empty"
        except Exception:  # noqa: BLE001 — one failed pass cannot stop the loop
            outcome = "failed"
        # A cancelled pass (shutdown) propagates without a report.
        self._emit(outcome, pending, embedded, started)

    async def _embed_pending(self) -> tuple[int, int]:
        async with asyncio.timeout(self._transaction_timeout):
            async with self._factory() as uow:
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
            async with self._factory() as uow:
                embedded = await uow.overviews.store(
                    [
                        (row.movie_id, vector)
                        for row, vector in zip(rows, vectors, strict=True)
                    ]
                )
                await uow.commit()
        return len(rows), embedded

    def _emit(
        self,
        outcome: Outcome,
        pending: int,
        embedded: int,
        started: float,
    ) -> None:
        if self._report is None:
            return
        try:
            self._report(
                EmbeddingPassEvent(
                    outcome, pending, embedded, int((monotonic() - started) * 1000)
                )
            )
        except Exception:  # noqa: BLE001, S110 — the loop is independent of telemetry
            pass
