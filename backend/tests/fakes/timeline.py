import asyncio
from types import TracebackType
from typing import Self
from uuid import UUID

from lumiere.application.ports.timeline import TimelineRepository
from lumiere.domain.access import GuestContext
from lumiere.domain.timeline import (
    TimelinePage,
    TimelineRequest,
    TimelineSelection,
    TimelineWindow,
)


class UnexpectedTimeline:
    async def execute(
        self, request: TimelineRequest, context: GuestContext
    ) -> TimelinePage:
        raise AssertionError("unexpected timeline request")


FAKE_VECTOR = (1.0,) + (0.0,) * 1535


class NoEmbedder:
    """Query embedder for requests without q: any call is a test failure."""

    async def embed(self, query: str) -> tuple[float, ...]:
        raise AssertionError("the unfiltered timeline must not embed")


class FakeQueryEmbedder:
    def __init__(
        self,
        vector: tuple[float, ...] = FAKE_VECTOR,
        *,
        error: Exception | None = None,
        delay: float = 0,
        events: list[str] | None = None,
    ) -> None:
        self.vector = vector
        self.error = error
        self.delay = delay
        self.queries: list[str] = []
        self.events = events if events is not None else []

    async def embed(self, query: str) -> tuple[float, ...]:
        self.queries.append(query)
        self.events.append("embed")
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.vector


class StubTimeline:
    def __init__(
        self, window: TimelineWindow, *, events: list[str] | None = None
    ) -> None:
        self.window = window
        self.reads: list[tuple[UUID, TimelineSelection]] = []
        self.opened = 0
        self.events = events if events is not None else []

    def __call__(self) -> "StubTimelineTransaction":
        self.opened += 1
        self.events.append("open")
        return StubTimelineTransaction(self)

    async def read(
        self, profile_id: UUID, selection: TimelineSelection
    ) -> TimelineWindow:
        self.reads.append((profile_id, selection))
        return self.window


class StubTimelineTransaction:
    def __init__(self, store: StubTimeline) -> None:
        self.timeline: TimelineRepository = store

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.rollback()

    async def commit(self) -> None:
        raise AssertionError("timeline reads must not commit")

    async def rollback(self) -> None:
        pass
