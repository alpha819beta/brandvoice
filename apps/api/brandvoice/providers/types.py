"""Shared types for the provider layer."""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

T = TypeVar("T")


class LlmMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ProviderResult(BaseModel, Generic[T]):
    """Unified return value from any LLM call."""

    data: Any                      # parsed Pydantic if schema, else str
    raw_text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    attempt: int = 1
    fallback_from: str | None = None


class CallContext(BaseModel):
    """Where this call came from, used for audit logging."""

    run_id: UUID | None = None
    node_id: UUID | None = None
    role: str = "completion"


class ProviderError(Exception):
    """Raised when an LLM call fails. retryable controls fallback behavior."""

    def __init__(self, message: str, *, retryable: bool = True, provider: str = "unknown") -> None:
        super().__init__(message)
        self.retryable = retryable
        self.provider = provider


# Per-1M-token pricing (USD). Update as providers change rates.
COST_RATES: dict[str, dict[str, float]] = {
    "openai:gpt-4o": {"in": 2.50, "out": 10.00},
    "openai:gpt-4o-mini": {"in": 0.15, "out": 0.60},
    "openai:text-embedding-3-small": {"in": 0.02, "out": 0.0},
    "anthropic:claude-3-5-sonnet-latest": {"in": 3.00, "out": 15.00},
    "anthropic:claude-3-5-sonnet-20241022": {"in": 3.00, "out": 15.00},
    "anthropic:claude-3-5-haiku-latest": {"in": 0.80, "out": 4.00},
}


def estimate_cost(provider: str, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    key = f"{provider}:{model}"
    rates = COST_RATES.get(key)
    if rates is None:
        return 0.0
    return (prompt_tokens * rates["in"] + completion_tokens * rates["out"]) / 1_000_000


class ProviderConfig(BaseModel):
    name: str
    chat_model: str
    cheap_model: str
    embedding_model: str | None = None


DEFAULT_OPENAI = ProviderConfig(
    name="openai",
    chat_model="gpt-4o",
    cheap_model="gpt-4o-mini",
    embedding_model="text-embedding-3-small",
)
DEFAULT_ANTHROPIC = ProviderConfig(
    name="anthropic",
    chat_model="claude-3-5-sonnet-latest",
    cheap_model="claude-3-5-haiku-latest",
)
