"""OpenAI provider adapter."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import instructor
from openai import AsyncOpenAI, APIConnectionError, APIStatusError, RateLimitError
from pydantic import BaseModel

from brandvoice.config import get_settings
from brandvoice.providers.types import (
    LlmMessage,
    ProviderError,
    ProviderResult,
    estimate_cost,
)


class OpenAIAdapter:
    name = "openai"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY missing")
        self._client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._instructor = instructor.from_openai(self._client, mode=instructor.Mode.TOOLS)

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
        formatted = [{"role": m.role, "content": m.content} for m in messages]
        try:
            if schema is None:
                resp = await asyncio.wait_for(
                    self._client.chat.completions.create(
                        model=model,
                        messages=formatted,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ),
                    timeout=timeout,
                )
                content = resp.choices[0].message.content or ""
                pt = resp.usage.prompt_tokens if resp.usage else 0
                ct = resp.usage.completion_tokens if resp.usage else 0
                data: Any = content
                raw_text = content
            else:
                data, raw = await asyncio.wait_for(
                    self._instructor.chat.completions.create_with_completion(
                        model=model,
                        messages=formatted,
                        response_model=schema,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ),
                    timeout=timeout,
                )
                pt = raw.usage.prompt_tokens if raw.usage else 0
                ct = raw.usage.completion_tokens if raw.usage else 0
                raw_text = data.model_dump_json()

        except RateLimitError as e:
            raise ProviderError(f"openai rate-limit: {e}", retryable=True, provider=self.name) from e
        except APIConnectionError as e:
            raise ProviderError(f"openai connection: {e}", retryable=True, provider=self.name) from e
        except APIStatusError as e:
            retryable = 500 <= e.status_code < 600
            raise ProviderError(
                f"openai {e.status_code}: {e}", retryable=retryable, provider=self.name
            ) from e
        except asyncio.TimeoutError as e:
            raise ProviderError("openai timeout", retryable=True, provider=self.name) from e
        except Exception as e:
            raise ProviderError(f"openai unknown: {e}", retryable=False, provider=self.name) from e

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

    async def embed(self, *, texts: list[str], model: str) -> tuple[list[list[float]], int, float]:
        resp = await self._client.embeddings.create(model=model, input=texts)
        vectors = [d.embedding for d in resp.data]
        pt = resp.usage.prompt_tokens if resp.usage else 0
        cost = estimate_cost(self.name, model, pt, 0)
        return vectors, pt, cost
