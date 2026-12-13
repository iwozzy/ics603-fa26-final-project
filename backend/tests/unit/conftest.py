import pytest

from lumiere.config import Settings

LLM_CAPS = (
    "LUMIERE_GLOBAL_LLM_PROVIDER_DAILY",
    "LUMIERE_SESSION_LLM_PROVIDER_DAILY",
    "LUMIERE_IP_LLM_PROVIDER_DAILY",
    "LUMIERE_GLOBAL_LLM_PROVIDER_TOTAL",
    "LUMIERE_SESSION_LLM_PROVIDER_TOTAL",
    "LUMIERE_IP_LLM_PROVIDER_TOTAL",
)


@pytest.fixture
def configured_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
        monkeypatch.delenv("LUMIERE_" + name.upper(), raising=False)
    monkeypatch.setenv(
        "LUMIERE_DATABASE_URL", "postgresql+psycopg://test@localhost/test"
    )
    monkeypatch.setenv("LUMIERE_TMDB_ACCESS_TOKEN", "synthetic-test-only")
    monkeypatch.setenv("LUMIERE_IP_HASH_KEY", "synthetic-test-only")
    monkeypatch.setenv("LUMIERE_AI_LLM_MODEL", "openai-chat:gpt-4.1-nano")
    monkeypatch.setenv("LUMIERE_AI_LLM_PHOTO_MODEL", "openai-chat:gpt-4.1-mini")
    monkeypatch.setenv("LUMIERE_AI_LLM_SUGGESTION_MODEL", "openai-chat:gpt-oss-120b")
    monkeypatch.setenv("LUMIERE_AI_EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("LUMIERE_AI_GATEWAY_BASE_URL", "http://gateway.test/v1")
    monkeypatch.setenv("LUMIERE_AI_GATEWAY_API_KEY", "synthetic-test-only")
    for name in (
        "LUMIERE_GLOBAL_REQUESTS_PER_MINUTE",
        "LUMIERE_SESSION_REQUESTS_PER_MINUTE",
        "LUMIERE_IP_REQUESTS_PER_MINUTE",
        "LUMIERE_BOOTSTRAP_REQUESTS_PER_IP_PER_MINUTE",
        "LUMIERE_GLOBAL_PROVIDER_DAILY",
        "LUMIERE_SESSION_PROVIDER_DAILY",
        "LUMIERE_IP_PROVIDER_DAILY",
        "LUMIERE_GLOBAL_PROVIDER_TOTAL",
        "LUMIERE_SESSION_PROVIDER_TOTAL",
        "LUMIERE_IP_PROVIDER_TOTAL",
        *LLM_CAPS,
    ):
        monkeypatch.setenv(name, "100")
    monkeypatch.delenv("LUMIERE_SEARCH_CACHE_MAX_AGE_SECONDS", raising=False)
