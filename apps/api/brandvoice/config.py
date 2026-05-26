"""Application configuration loaded from environment."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    openrouter_api_key: str | None = None
    cohere_api_key: str | None = None
    langsmith_api_key: str | None = None
    langsmith_project: str = "brandvoice"

    database_url: str = (
        "postgresql+asyncpg://brandvoice:brandvoice@localhost:5433/brandvoice"
    )

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_cors_origins: str = "http://localhost:3000"

    agent_max_rewrite_iterations: int = 3
    ai_tells_threshold: float = 0.75
    brand_voice_threshold: float = 0.60

    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.api_cors_origins.split(",") if o.strip()]

    @property
    def has_anthropic(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def primary_provider(self) -> str:
        # Anthropic auto-promotes to primary when key is present.
        if self.has_anthropic:
            return "anthropic"
        if self.has_openai:
            return "openai"
        raise RuntimeError(
            "No LLM provider configured. Set OPENAI_API_KEY and/or ANTHROPIC_API_KEY."
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
