from collections.abc import Callable

import httpx

from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.bootstrap import build_container
from lumiere.config import Settings
from lumiere.main import create_app
from tests.integration.persistence.conftest import TEST_DATABASE_URL


async def test_readiness_uses_database_without_provider(
    uows: Callable[[], PostgresAccessUnitOfWork],
) -> None:
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        tmdb_access_token="synthetic-test-only",
        ip_hash_key="synthetic-test-only",
        tmdb_base_url="http://127.0.0.1:1",
        global_requests_per_minute=10,
        session_requests_per_minute=10,
        ip_requests_per_minute=10,
        bootstrap_requests_per_ip_per_minute=10,
        global_provider_daily=10,
        session_provider_daily=10,
        ip_provider_daily=10,
        global_provider_total=10,
        session_provider_total=10,
        ip_provider_total=10,
        ai_llm_model="openai-chat:synthetic-model",
        ai_llm_photo_model="openai-chat:synthetic-photo-model",
        ai_llm_suggestion_model="openai-chat:synthetic-suggestion-model",
        ai_embedding_model="synthetic-embedding-model",
        ai_gateway_base_url="http://gateway.test/v1",
        ai_gateway_api_key="synthetic-test-only",
        global_llm_provider_daily=10,
        session_llm_provider_daily=10,
        ip_llm_provider_daily=10,
        global_llm_provider_total=10,
        session_llm_provider_total=10,
        ip_llm_provider_total=10,
    )
    container = build_container(settings)
    requests: list[httpx.Request] = []

    async def record(request: httpx.Request) -> None:
        requests.append(request)

    container.client.event_hooks["request"].append(record)
    try:
        await container.startup()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(container.services)),
            base_url="http://app.test",
        ) as client:
            assert (await client.get("/health/live")).status_code == 200
            assert (await client.get("/health/ready")).status_code == 200
        assert requests == []
    finally:
        await container.close()
