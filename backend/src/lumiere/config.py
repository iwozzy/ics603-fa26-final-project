from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from lumiere.domain.access import UsagePolicy

Positive = Annotated[int, Field(gt=0)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LUMIERE_", env_file=None, hide_input_in_errors=True, extra="ignore"
    )
    database_url: SecretStr
    tmdb_access_token: SecretStr
    ip_hash_key: SecretStr
    ai_llm_model: str
    ai_llm_photo_model: str
    ai_llm_suggestion_model: str
    ai_embedding_model: str
    ai_gateway_base_url: str
    ai_gateway_api_key: SecretStr
    tmdb_base_url: str = "https://api.themoviedb.org"
    trusted_proxy_cidrs: tuple[str, ...] = ()
    telemetry_enabled: bool = False
    static_dir: Path | None = None
    search_cache_max_age_seconds: Positive = 300
    global_requests_per_minute: Positive
    session_requests_per_minute: Positive
    ip_requests_per_minute: Positive
    bootstrap_requests_per_ip_per_minute: Positive
    global_provider_daily: Positive
    session_provider_daily: Positive
    ip_provider_daily: Positive
    global_provider_total: Positive
    session_provider_total: Positive
    ip_provider_total: Positive
    global_llm_provider_daily: Positive
    session_llm_provider_daily: Positive
    ip_llm_provider_daily: Positive
    global_llm_provider_total: Positive
    session_llm_provider_total: Positive
    ip_llm_provider_total: Positive

    @field_validator("database_url")
    @classmethod
    def validate_database(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Postgres with psycopg is required")
        return value

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def validate_proxies(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        from ipaddress import ip_network

        for cidr in value:
            ip_network(cidr)
        return value

    @field_validator("static_dir")
    @classmethod
    def validate_static_dir(cls, value: Path | None) -> Path | None:
        if value is not None and not (value / "index.html").is_file():
            raise ValueError("static directory must contain index.html")
        return value

    @field_validator("ai_llm_model", "ai_llm_photo_model", "ai_llm_suggestion_model")
    @classmethod
    def validate_llm_model(cls, value: str) -> str:
        prefix, separator, model_id = value.partition(":")
        if prefix != "openai-chat" or not separator or not model_id.strip():
            raise ValueError("an openai-chat:<model-id> model is required")
        return value

    @field_validator("ai_embedding_model")
    @classmethod
    def validate_embedding_model(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a nonblank embedding model is required")
        return value

    @field_validator("ip_hash_key", "tmdb_access_token", "ai_gateway_api_key")
    @classmethod
    def validate_nonempty(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("a nonempty runtime value is required")
        return value

    def usage_policy(self) -> UsagePolicy:
        return UsagePolicy(
            **{name: getattr(self, name) for name in UsagePolicy.__dataclass_fields__}
        )
