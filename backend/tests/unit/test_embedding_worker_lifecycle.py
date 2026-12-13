import asyncio
from typing import cast, override

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from lumiere import bootstrap
from lumiere.adapters.outbound.persistence.overview_embedding_unit_of_work import (
    PostgresOverviewEmbeddingUnitOfWork,
)
from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
from lumiere.application.ports.overview_embeddings import (
    EmbeddingPassObservation,
    PendingOverview,
)
from lumiere.application.use_cases.following import FollowPerson
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.application.use_cases.watchlist import SaveMovie
from lumiere.config import Settings
from lumiere.domain.access import UsagePolicy
from lumiere.observability import ObservedFollowPerson, ObservedSaveMovie
from tests.fakes.embeddings import (
    BlockingEmbedder,
    MemoryOverviewEmbeddings,
    idle_embedding_worker,
    recording,
)
from tests.unit.test_accounting_lifecycle import (
    POLICY,
    ControlledAccess,
    EngineProbe,
    make_container,
)


def runtime_settings() -> Settings:
    # model_construct bypasses all environment discovery; values are test-only.
    return Settings.model_construct(
        _fields_set=None,
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:1/unused"),
        tmdb_access_token=SecretStr("synthetic"),
        ip_hash_key=SecretStr("synthetic"),
        ai_llm_model="openai-chat:synthetic-model",
        ai_llm_photo_model="openai-chat:synthetic-photo-model",
        ai_llm_suggestion_model="openai-chat:synthetic-suggestion-model",
        ai_embedding_model="synthetic-embedding-model",
        ai_gateway_base_url="http://gateway.test/v1",
        ai_gateway_api_key=SecretStr("synthetic"),
        **{name: 100 for name in UsagePolicy.__dataclass_fields__},
    )


async def test_startup_triggers_one_pass() -> None:
    events: list[EmbeddingPassObservation] = []
    access = ControlledAccess()
    admission = UsageAdmissionService(access, POLICY)
    container = make_container(
        access, admission, EngineProbe(access), idle_embedding_worker(recording(events))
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


async def test_filmography_completion_wakes_only_embeddings() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        on_finished = container.filmography_hydrator._on_finished
        assert on_finished == container.embedding_worker.request
    finally:
        await container.close()


async def test_follow_commit_requests_pass() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        observed = cast(ObservedFollowPerson, container.services.follow_person)
        follow = cast(FollowPerson, observed.inner)
        assert follow._on_committed == container.embedding_worker.request
    finally:
        await container.close()


async def test_watchlist_save_wakes_only_embeddings() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        observed = cast(ObservedSaveMovie, container.services.save_movie)
        save = cast(SaveMovie, observed.inner)
        assert save._on_committed == container.embedding_worker.request
    finally:
        await container.close()


async def test_container_has_no_movie_credits_worker_pool() -> None:
    container = bootstrap.build_container(runtime_settings())
    try:
        assert "movie_credits_worker" not in container.pools._pools
        assert not hasattr(container, "movie_credits_worker")
    finally:
        await container.close()


async def test_worker_pool_is_single_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engines: list[Engine] = []
    monkeypatch.setattr(bootstrap, "instrument_database", engines.append)
    container = bootstrap.build_container(runtime_settings())
    try:
        pool = container.pools.get("embeddings_worker")
        connection_pool = pool.engine.pool
        assert isinstance(connection_pool, AsyncAdaptedQueuePool)
        assert connection_pool.size() == 1
        assert connection_pool._max_overflow == 0
        assert pool.engine.sync_engine in engines
        worker_uow = container.embedding_worker.factory()
        assert isinstance(worker_uow, PostgresOverviewEmbeddingUnitOfWork)
        assert worker_uow.factory is pool.sessions
    finally:
        await container.close()


async def test_close_stops_worker_before_pools_dispose() -> None:
    embedder = BlockingEmbedder()
    worker = OverviewEmbeddingWorker(
        MemoryOverviewEmbeddings([PendingOverview(1, "Story")]), embedder
    )

    class WorkerFirstProbe(EngineProbe):
        @override
        async def close(self) -> None:
            assert embedder.cancelled, "pools disposed while the worker still ran"
            await super().close()

    access = ControlledAccess()
    admission = UsageAdmissionService(access, POLICY)
    probe = WorkerFirstProbe(access)
    container = make_container(access, admission, probe, worker)
    try:
        await container.startup()
        await asyncio.wait_for(embedder.started.wait(), 1)
    finally:
        await asyncio.wait_for(container.close(), 1)
    assert embedder.cancelled and probe.disposed
