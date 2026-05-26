"""ProviderRouter: primary -> fallback with retries, circuit-breaker, audit logging."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import deque
from functools import lru_cache
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.config import get_settings
from brandvoice.db.models import LlmCall
from brandvoice.providers.anthropic_adapter import AnthropicAdapter
from brandvoice.providers.openai_adapter import OpenAIAdapter
from brandvoice.providers.types import (
    DEFAULT_ANTHROPIC,
    DEFAULT_OPENAI,
    CallContext,
    LlmMessage,
    ProviderConfig,
    ProviderError,
    ProviderResult,
)

log = logging.getLogger("brandvoice.router")


class CircuitBreaker:
    """Trip after N consecutive failures within `window_s`; recover after `cooldown_s`."""

    def __init__(self, threshold: int = 3, window_s: float = 60.0, cooldown_s: float = 300.0):
        self.threshold = threshold
        self.window_s = window_s
        self.cooldown_s = cooldown_s
        self._failures: dict[str, deque[float]] = {}
        self._tripped_until: dict[str, float] = {}

    def is_open(self, provider: str) -> bool:
        until = self._tripped_until.get(provider, 0)
        return time.time() < until

    def record_success(self, provider: str) -> None:
        self._failures.pop(provider, None)

    def record_failure(self, provider: str) -> None:
        now = time.time()
        q = self._failures.setdefault(provider, deque())
        q.append(now)
        while q and now - q[0] > self.window_s:
            q.popleft()
        if len(q) >= self.threshold:
            self._tripped_until[provider] = now + self.cooldown_s
            log.warning(
                "circuit-breaker tripped for %s until +%ss", provider, self.cooldown_s
            )


class ProviderRouter:
    def __init__(self) -> None:
        settings = get_settings()
        self._adapters: dict[str, Any] = {}
        self._configs: dict[str, ProviderConfig] = {}
        if settings.has_anthropic:
            self._adapters["anthropic"] = AnthropicAdapter()
            self._configs["anthropic"] = DEFAULT_ANTHROPIC
        if settings.has_openai:
            self._adapters["openai"] = OpenAIAdapter()
            self._configs["openai"] = DEFAULT_OPENAI
        if not self._adapters:
            raise RuntimeError("No LLM provider configured")
        self._breaker = CircuitBreaker()
        # Auto-promote: anthropic primary when present, else openai.
        self._primary = "anthropic" if "anthropic" in self._adapters else "openai"
        self._fallbacks: list[str] = [p for p in self._adapters if p != self._primary]

    @property
    def primary(self) -> str:
        return self._primary

    @property
    def fallbacks(self) -> list[str]:
        return list(self._fallbacks)

    def model_for(self, provider: str, *, cheap: bool = False) -> str:
        cfg = self._configs[provider]
        return cfg.cheap_model if cheap else cfg.chat_model

    async def chat(
        self,
        *,
        messages: list[LlmMessage],
        schema: type[BaseModel] | None = None,
        cheap: bool = False,
        max_tokens: int = 1500,
        temperature: float = 0.7,
        timeout: float = 60.0,
        max_retries: int = 2,
        context: CallContext | None = None,
        session: AsyncSession | None = None,
    ) -> ProviderResult:
        order = [self._primary] + self._fallbacks
        order = [p for p in order if not self._breaker.is_open(p)]
        if not order:
            order = [self._primary]   # all open: try primary anyway

        last_err: Exception | None = None
        fallback_from: str | None = None

        for provider in order:
            adapter = self._adapters[provider]
            model = self.model_for(provider, cheap=cheap)
            for attempt in range(1, max_retries + 1):
                try:
                    started = time.perf_counter()
                    result = await adapter.chat(
                        messages=messages,
                        model=model,
                        schema=schema,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        timeout=timeout,
                    )
                    result.attempt = attempt
                    result.fallback_from = fallback_from
                    self._breaker.record_success(provider)
                    if session is not None and context is not None:
                        await self._log_call(
                            session,
                            context=context,
                            messages=messages,
                            result=result,
                            error=None,
                        )
                    log.info(
                        "llm.ok provider=%s model=%s attempt=%s tokens=%s+%s cost=$%.5f %sms",
                        provider,
                        model,
                        attempt,
                        result.prompt_tokens,
                        result.completion_tokens,
                        result.cost_usd,
                        result.latency_ms,
                    )
                    return result
                except ProviderError as e:
                    last_err = e
                    log.warning(
                        "llm.err provider=%s attempt=%s retryable=%s: %s",
                        provider,
                        attempt,
                        e.retryable,
                        e,
                    )
                    self._breaker.record_failure(provider)
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    if session is not None and context is not None:
                        await self._log_call(
                            session,
                            context=context,
                            messages=messages,
                            result=None,
                            error=str(e),
                            provider=provider,
                            model=model,
                            attempt=attempt,
                            latency_ms=latency_ms,
                            fallback_from=fallback_from,
                        )
                    if not e.retryable:
                        break
                    if attempt < max_retries:
                        delay = min(2.0, 0.3 * (2 ** (attempt - 1))) + random.uniform(0, 0.3)
                        await asyncio.sleep(delay)
            fallback_from = provider

        assert last_err is not None
        raise last_err

    async def embed(self, *, texts: list[str]) -> tuple[list[list[float]], int, float]:
        # Embeddings live on OpenAI in v1.
        if "openai" not in self._adapters:
            raise RuntimeError("Embeddings require OPENAI_API_KEY")
        settings = get_settings()
        return await self._adapters["openai"].embed(
            texts=texts, model=settings.embedding_model
        )

    async def _log_call(
        self,
        session: AsyncSession,
        *,
        context: CallContext,
        messages: list[LlmMessage],
        result: ProviderResult | None,
        error: str | None,
        provider: str | None = None,
        model: str | None = None,
        attempt: int = 1,
        latency_ms: int = 0,
        fallback_from: str | None = None,
    ) -> None:
        if context.run_id is None:
            return
        prompt_payload = {"messages": [m.model_dump() for m in messages]}
        if result is not None:
            response_payload: Any = (
                result.data.model_dump()
                if isinstance(result.data, BaseModel)
                else {"text": str(result.data)}
            )
            row = LlmCall(
                run_id=context.run_id,
                node_id=context.node_id,
                provider=result.provider,
                model=result.model,
                role=context.role,
                prompt=prompt_payload,
                response=response_payload,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_usd=result.cost_usd,
                latency_ms=result.latency_ms,
                attempt=result.attempt,
                fallback_from=result.fallback_from,
            )
        else:
            row = LlmCall(
                run_id=context.run_id,
                node_id=context.node_id,
                provider=provider or "unknown",
                model=model or "unknown",
                role=context.role,
                prompt=prompt_payload,
                response=None,
                latency_ms=latency_ms,
                attempt=attempt,
                fallback_from=fallback_from,
                error=error,
            )
        session.add(row)
        await session.flush()


@lru_cache(maxsize=1)
def get_router() -> ProviderRouter:
    return ProviderRouter()
