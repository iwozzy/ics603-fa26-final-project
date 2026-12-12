import asyncio
from typing import cast, override

import pytest
from sqlalchemy import Engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from lumiere import bootstrap
from lumiere.adapters.outbound.persistence.movie_credits_unit_of_work import (
    PostgresMovieCreditsUnitOfWork,
)
from lumiere.application.movie_credits_worker import MovieCreditsWorker
from lumiere.application.ports.movie_credits import MovieCreditsPassObservation
from lumiere.application.use_cases.following import FollowPerson
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.application.use_cases.watchlist import SaveMovie
from lumiere.application.wakeups import Wakeups
from lumiere.observability import (
    ObservedFollowPerson,
    ObservedSaveMovie,
    observe_movie_credits_batch,
    observe_movie_credits_pass,
)
from tests.fakes.embeddings import recording
from tests.fakes.gate import RecordingGate
from tests.fakes.hydration import ControlledHydrationClock
from tests.fakes.movie_credits import (
    MemoryMovieCredits,
    ScriptedMovieCreditsCatalog,
    idle_movie_credits_worker,
    pending_movies,
)
from tests.unit.test_accounting_lifecycle import (
    POLICY,
    ControlledAccess,
    EngineProbe,
    make_container,
)
from tests.unit.test_embedding_worker_lifecycle import runtime_settings


async def test_startup_triggers_one_pass() -> None:
    events: list[MovieCreditsPassObservation] = []
    access = ControlledAccess()
    admission = UsageAdmissionService(access, POLICY)
    container = make_container(
        access,
        admission,
        EngineProbe(access),
        movie_credits_worker=idle_movie_credits_worker(recording(events)),
    )
    try:
        await container.startup()
        async with asyncio.timeout(1):
            while not events:
                await asyncio.sleep(0)
        for _ in range(20):
            await asyncio.sleep(0)
        assert [event.outcome for event in events] == ["empty"]
    finally:
        await container.close()


async def test_hydration_completion_wakes_both_workers() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        on_finished = container.filmography_hydrator._on_finished
        assert isinstance(on_finished, Wakeups)
        assert on_finished.listeners == (
            container.embedding_worker.request,
            container.movie_credits_worker.request,
        )
    finally:
        await container.close()


async def test_save_movie_commit_wakes_both_workers() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        observed = cast(ObservedSaveMovie, container.services.save_movie)
        save = cast(SaveMovie, observed.inner)
        assert isinstance(save._on_committed, Wakeups)
        assert save._on_committed.listeners == (
            container.embedding_worker.request,
            container.movie_credits_worker.request,
        )
    finally:
        await container.close()


async def test_follow_commit_wakes_only_embeddings() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        observed = cast(ObservedFollowPerson, container.services.follow_person)
        follow = cast(FollowPerson, observed.inner)
        assert follow._on_committed == container.embedding_worker.request
    finally:
        await container.close()


async def test_movies_writer_does_not_wake_movie_credits() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        wake = container.movie_credits_worker.request
        held = list(vars(container.movies_writer).values())
        for value in list(held):
            if isinstance(value, Wakeups):
                held.extend(value.listeners)
        assert all(value != wake for value in held)
    finally:
        await container.close()


async def test_worker_pool_is_single_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engines: list[Engine] = []
    monkeypatch.setattr(bootstrap, "instrument_database", engines.append)
    container = bootstrap.build_container(runtime_settings())
    try:
        pool = container.pools.get("movie_credits_worker")
        connection_pool = pool.engine.pool
        assert isinstance(connection_pool, AsyncAdaptedQueuePool)
        assert connection_pool.size() == 1
        assert connection_pool._max_overflow == 0
        assert pool.engine.sync_engine in engines
        worker_uow = container.movie_credits_worker.factory()
        assert isinstance(worker_uow, PostgresMovieCreditsUnitOfWork)
        assert worker_uow.factory is pool.sessions
    finally:
        await container.close()


async def test_close_stops_worker_before_pools_dispose() -> None:
    store = MemoryMovieCredits(pending_movies(1))
    store.write_gate.clear()
    worker = MovieCreditsWorker(
        store,
        ScriptedMovieCreditsCatalog(),
        RecordingGate(),
        ControlledHydrationClock(),
    )

    class WorkerFirstProbe(EngineProbe):
        @override
        async def close(self) -> None:
            assert store.write_cancelled, "pools disposed while the worker still ran"
            await super().close()

    access = ControlledAccess()
    admission = UsageAdmissionService(access, POLICY)
    probe = WorkerFirstProbe(access)
    container = make_container(access, admission, probe, movie_credits_worker=worker)
    try:
        await container.startup()
        await asyncio.wait_for(store.write_started.wait(), 1)
    finally:
        await asyncio.wait_for(container.close(), 1)
    assert store.write_cancelled and probe.disposed


async def test_worker_observes_runs_and_batches() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        worker = container.movie_credits_worker
        assert worker._observe is observe_movie_credits_pass
        assert worker._observe_batch is observe_movie_credits_batch
    finally:
        await container.close()
