"""Per-run event bus for SSE streaming.

A single in-process registry of asyncio.Queues, keyed by run_id.
Single-worker FastAPI is assumed (Railway free tier). For multi-worker, replace
with Redis pub/sub.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

_QUEUES: dict[UUID, asyncio.Queue[dict[str, Any] | None]] = {}


def register(run_id: UUID) -> asyncio.Queue[dict[str, Any] | None]:
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=512)
    _QUEUES[run_id] = queue
    return queue


def get(run_id: UUID) -> asyncio.Queue[dict[str, Any] | None] | None:
    return _QUEUES.get(run_id)


def unregister(run_id: UUID) -> None:
    _QUEUES.pop(run_id, None)


async def publish(run_id: UUID, event: dict[str, Any]) -> None:
    queue = _QUEUES.get(run_id)
    if queue is None:
        return
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        # Drop oldest to keep stream live.
        try:
            queue.get_nowait()
        except Exception:
            pass
        try:
            queue.put_nowait(event)
        except Exception:
            pass


async def close(run_id: UUID) -> None:
    queue = _QUEUES.get(run_id)
    if queue is not None:
        await queue.put(None)
