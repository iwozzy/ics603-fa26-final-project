import asyncio
from types import TracebackType
from typing import Self

import pytest

from lumiere.application.batch_writer import BatchWriter


class FakeUnitOfWork:
    def __init__(self, store: "FakeStore") -> None:
        self.store = store

    async def __aenter__(self) -> Self:
        self.store.attempts += 1
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    async def commit(self) -> None:
        self.store.commits += 1


class FakeStore:
    def __init__(self) -> None:
        self.attempts = 0
        self.commits = 0
        self.persisted: list[tuple[int, ...]] = []
        self.errors: list[Exception] = []
        self.gate: asyncio.Event | None = None
        self.entered = asyncio.Event()

    def __call__(self) -> FakeUnitOfWork:
        return FakeUnitOfWork(self)

    async def persist(self, uow: FakeUnitOfWork, batch: tuple[int, ...]) -> None:
        assert uow.store is self
        self.persisted.append(batch)
        self.entered.set()
        if self.errors:
            raise self.errors.pop(0)
        if self.gate is not None:
            await self.gate.wait()


async def test_task_names_follow_writer_name() -> None:
    store = FakeStore()
    store.gate = asyncio.Event()
    writer = BatchWriter(store, store.persist, name="sample", shutdown_timeout=0.01)
    writer.start()
    try:
        assert writer.enqueue((1,))
        await asyncio.wait_for(store.entered.wait(), 1)
        names = {t.get_name() for t in asyncio.all_tasks()}
        assert {"sample-dispatcher", "sample-batch"} <= names
    finally:
        await writer.close()
    assert not [t for t in asyncio.all_tasks() if t.get_name().startswith("sample-")]


async def test_independent_writers_do_not_share_capacity() -> None:
    blocked, free = FakeStore(), FakeStore()
    blocked.gate, free.gate = asyncio.Event(), asyncio.Event()
    a = BatchWriter(
        blocked, blocked.persist, name="a", max_pending=1, shutdown_timeout=0.01
    )
    b = BatchWriter(free, free.persist, name="b", max_pending=1, shutdown_timeout=0.01)
    a.start()
    b.start()
    try:
        assert a.enqueue((1,))
        await asyncio.wait_for(blocked.entered.wait(), 1)
        assert not a.enqueue((2,))
        assert b.enqueue((1,))
    finally:
        await asyncio.gather(a.close(), b.close())


async def test_each_attempt_uses_fresh_unit_of_work_and_persist() -> None:
    store = FakeStore()
    store.errors = [RuntimeError("synthetic")]
    writer = BatchWriter(store, store.persist, name="sample", retry_delay=0)
    writer.start()
    try:
        assert writer.enqueue((1, 2))
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    assert store.attempts == 2 and store.commits == 1
    assert store.persisted == [(1, 2), (1, 2)]


def test_bounds_error_names_writer() -> None:
    store = FakeStore()
    with pytest.raises(ValueError, match="sample writer bounds must be positive"):
        BatchWriter(store, store.persist, name="sample", max_pending=0)
