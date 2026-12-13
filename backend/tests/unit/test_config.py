from pathlib import Path

import pytest
from pydantic import ValidationError

from lumiere.config import Settings
from tests.unit.conftest import LLM_CAPS


@pytest.mark.usefixtures("configured_environment")
def test_search_cache_lifetime_defaults_to_300_seconds() -> None:
    assert Settings().search_cache_max_age_seconds == 300


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize("seconds", [10, 10001])
def test_search_cache_lifetime_from_environment(
    monkeypatch: pytest.MonkeyPatch, seconds: int
) -> None:
    monkeypatch.setenv("LUMIERE_SEARCH_CACHE_MAX_AGE_SECONDS", str(seconds))
    assert Settings().search_cache_max_age_seconds == seconds


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize("value", ["0", "-1", "1.5", "invalid"])
def test_invalid_search_cache_lifetime_is_rejected(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("LUMIERE_SEARCH_CACHE_MAX_AGE_SECONDS", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
def test_unprefixed_cache_lifetime_does_not_override_app_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SEARCH_CACHE_MAX_AGE_SECONDS", "42")
    assert Settings().search_cache_max_age_seconds == 300


@pytest.mark.usefixtures("configured_environment")
def test_unprefixed_cap_cannot_satisfy_required_app_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LUMIERE_GLOBAL_PROVIDER_TOTAL")
    monkeypatch.setenv("GLOBAL_PROVIDER_TOTAL", "100")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert [(item["loc"], item["type"]) for item in error.value.errors()] == [
        (("global_provider_total",), "missing")
    ]


@pytest.mark.usefixtures("configured_environment")
def test_prefixed_optional_runtime_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUMIERE_TMDB_BASE_URL", "http://provider.test")
    monkeypatch.setenv("LUMIERE_TRUSTED_PROXY_CIDRS", '["127.0.0.0/8"]')
    monkeypatch.setenv("LUMIERE_TELEMETRY_ENABLED", "true")
    settings = Settings()
    assert settings.tmdb_base_url == "http://provider.test"
    assert settings.trusted_proxy_cidrs == ("127.0.0.0/8",)
    assert settings.telemetry_enabled is True


@pytest.mark.usefixtures("configured_environment")
def test_llm_provider_caps_are_required_and_mapped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for offset, name in enumerate(LLM_CAPS):
        monkeypatch.setenv(name, str(200 + offset))
    policy = Settings().usage_policy()
    assert (
        policy.global_llm_provider_daily,
        policy.session_llm_provider_daily,
        policy.ip_llm_provider_daily,
        policy.global_llm_provider_total,
        policy.session_llm_provider_total,
        policy.ip_llm_provider_total,
    ) == (200, 201, 202, 203, 204, 205)
    monkeypatch.delenv("LUMIERE_IP_LLM_PROVIDER_TOTAL")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert [item["loc"] for item in error.value.errors()] == [
        ("ip_llm_provider_total",)
    ]


@pytest.mark.usefixtures("configured_environment")
def test_llm_provider_caps_must_be_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUMIERE_SESSION_LLM_PROVIDER_DAILY", "0")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
def test_ai_settings_parse() -> None:
    settings = Settings()
    assert settings.ai_llm_model == "openai-chat:gpt-4.1-nano"
    assert settings.ai_gateway_base_url == "http://gateway.test/v1"
    assert settings.ai_gateway_api_key.get_secret_value() == "synthetic-test-only"


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize(
    "name",
    [
        "LUMIERE_AI_LLM_MODEL",
        "LUMIERE_AI_GATEWAY_BASE_URL",
        "LUMIERE_AI_GATEWAY_API_KEY",
    ],
)
def test_ai_settings_are_required(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LUMIERE_AI_LLM_MODEL", "openai:gpt-4.1-nano"),
        ("LUMIERE_AI_LLM_MODEL", "gpt-4.1-nano"),
        ("LUMIERE_AI_LLM_MODEL", "openai-chat:"),
        ("LUMIERE_AI_LLM_MODEL", "openai-chat:  "),
        ("LUMIERE_AI_GATEWAY_API_KEY", "  "),
    ],
)
def test_invalid_ai_settings_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "gpt-4.1-nano" not in str(error.value)


@pytest.mark.usefixtures("configured_environment")
def test_photo_model_parses() -> None:
    assert Settings().ai_llm_photo_model == "openai-chat:gpt-4.1-mini"


@pytest.mark.usefixtures("configured_environment")
def test_photo_model_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LUMIERE_AI_LLM_PHOTO_MODEL")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize(
    "value", ["gpt-4o", "openai:gpt-4o", "openai-chat:", "openai-chat:  "]
)
def test_photo_model_must_be_openai_chat(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("LUMIERE_AI_LLM_PHOTO_MODEL", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
def test_suggestion_model_parses() -> None:
    assert Settings().ai_llm_suggestion_model == "openai-chat:gpt-oss-120b"


@pytest.mark.usefixtures("configured_environment")
def test_suggestion_model_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LUMIERE_AI_LLM_SUGGESTION_MODEL")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
@pytest.mark.parametrize(
    "value", ["gpt-oss-120b", "openai:gpt-oss-120b", "openai-chat:", "openai-chat:  "]
)
def test_suggestion_model_must_be_openai_chat(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("LUMIERE_AI_LLM_SUGGESTION_MODEL", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
def test_static_dir_defaults_to_none() -> None:
    assert Settings().static_dir is None


@pytest.mark.usefixtures("configured_environment")
def test_static_dir_with_index(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    assert Settings().static_dir == tmp_path


@pytest.mark.usefixtures("configured_environment")
def test_static_dir_without_index_is_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.usefixtures("configured_environment")
def test_embedding_model_is_required_and_nonblank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LUMIERE_AI_EMBEDDING_MODEL", raising=False)
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("LUMIERE_AI_EMBEDDING_MODEL", "  ")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("LUMIERE_AI_EMBEDDING_MODEL", "text-embedding-3-small")
    assert Settings().ai_embedding_model == "text-embedding-3-small"
