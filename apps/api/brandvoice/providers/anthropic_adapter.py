"""Anthropic provider adapter."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import instructor
from anthropic import (
    APIConnectionError,
    APIStatusError,
    AsyncAnthropic,
    RateLimitError,
)
from pydantic import BaseModel

from brandvoice.config import get_settings
from brandvoice.providers.types import (
    LlmMessage,
    ProviderError,
    ProviderResult,
    estimate_cost,
)


class AnthropicAdapter:
    name = "anthropic"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY missing")
        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)
        self._instructor = instructor.from_anthropic(
            self._client, mode=instructor.Mode.ANTHROPIC_TOOLS
        )

    @staticmethod
    def _split(messages: list[LlmMessage]) -> tuple[str | None, list[dict]]:
        sys_parts = [m.content for m in messages if m.role == "system"]
        sys = "\n\n".join(sys_parts) if sys_parts else None
        rest = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        return sys, rest

    async def chat(
        self,
        *,
        messages: list[LlmMessage],
        model: str,
        schema: type[BaseModel] | None = None,
        max_tokens: int = 1500,
        temperature: float = 0.7,
        timeout: float = 60.0,
    ) -> ProviderResult:
        started = time.perf_counter()
        system, rest = self._split(messages)
        try:
            if schema is None:
                resp = await asyncio.wait_for(
                    self._client.messages.create(
                        model=model,
                        system=system or "",
                        messages=rest,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ),
                    timeout=timeout,
                )
                content = "".join(
                    block.text for block in resp.content if getattr(block, "type", None) == "text"
                )
                pt = resp.usage.input_tokens
                ct = resp.usage.output_tokens
                data: Any = content
                raw_text = content
            else:
                data, raw = await asyncio.wait_for(
                    self._instructor.messages.create_with_completion(
                        model=model,
                        system=system or "",
                        messages=rest,
                        response_model=schema,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ),
                    timeout=timeout,
                )
                pt = raw.usage.input_tokens
                ct = raw.usage.output_tokens
                raw_text = data.model_dump_json()

        except RateLimitError as e:
            raise ProviderError(
                f"anthropic rate-limit: {e}", retryable=True, provider=self.name
            ) from e
        except APIConnectionError as e:
            raise ProviderError(
                f"anthropic connection: {e}", retryable=True, provider=self.name
            ) from e
        except APIStatusError as e:
            retryable = 500 <= e.status_code < 600
            raise ProviderError(
                f"anthropic {e.status_code}: {e}", retryable=retryable, provider=self.name
            ) from e
        except asyncio.TimeoutError as e:
            raise ProviderError("anthropic timeout", retryable=True, provider=self.name) from e
        except Exception as e:
            raise ProviderError(f"anthropic unknown: {e}", retryable=False, provider=self.name) from e

        latency_ms = int((time.perf_counter() - started) * 1000)
        return ProviderResult(
            data=data,
            raw_text=raw_text,
            provider=self.name,
            model=model,
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=estimate_cost(self.name, model, pt, ct),
            latency_ms=latency_ms,
        )
