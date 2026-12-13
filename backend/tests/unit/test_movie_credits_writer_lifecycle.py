import asyncio

import pytest
from sqlalchemy import Engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from lumiere import bootstrap
from lumiere.adapters.outbound.persistence.movie_credits_unit_of_work import (
    PostgresMovieCreditsUnitOfWork,
)
from lumiere.application.movie_credits_writer import MovieCreditsWriter
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.observability import (
    observe_movie_credits_write,
    record_movie_credits_write,
)
from tests.fakes.movie_credits import MemoryMovieCredits, hydrated_movie
from tests.unit.test_accounting_lifecycle import (
    POLICY,
    ControlledAccess,
    EngineProbe,
    make_container,
)
from tests.unit.test_embedding_worker_lifecycle import runtime_settings


async def test_startup_starts_the_writer_and_close_drains_then_closes_it() -> None:
    store = MemoryMovieCredits()
    store.write_gate.clear()
    writer = MovieCreditsWriter(store, shutdown_timeout=1)
    access = ControlledAccess()
    admission = UsageAdmissionService(access, POLICY)
    container = make_container(
        access, admission, EngineProbe(access), movie_credits_writer=writer
    )
    try:
        await container.startup()
        assert writer.enqueue((hydrated_movie(1),))
        await asyncio.wait_for(store.write_started.wait(), 1)
        store.write_gate.set()
    finally:
        await asyncio.wait_for(container.close(), 1)
    assert store.writes == [([1], [])]
    assert writer.enqueue((hydrated_movie(2),)) is False


async def test_build_container_registers_the_writer_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engines: list[Engine] = []
    monkeypatch.setattr(bootstrap, "instrument_database", engines.append)
    container = bootstrap.build_container(runtime_settings())
    try:
        pool = container.pools.get("movie_credits_writer")
        connection_pool = pool.engine.pool
        movies_pool = container.pools.get("movie_writer").engine.pool
        assert isinstance(connection_pool, AsyncAdaptedQueuePool)
        assert isinstance(movies_pool, AsyncAdaptedQueuePool)
        assert connection_pool.size() == movies_pool.size()
        assert connection_pool._max_overflow == movies_pool._max_overflow
        assert pool.engine.sync_engine in engines
        writer = container.movie_credits_writer
        uow = writer.uow_factory()
        assert isinstance(uow, PostgresMovieCreditsUnitOfWork)
        assert uow.factory is pool.sessions
        assert writer.observe is observe_movie_credits_write
        assert writer.report is record_movie_credits_write
    finally:
        await container.close()
