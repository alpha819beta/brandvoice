"""Run + audit endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sse_starlette.sse import EventSourceResponse

from brandvoice.agent import events
from brandvoice.agent.runner import start_run
from brandvoice.db.models import Brand, Draft, LlmCall, Run, RunNode
from brandvoice.db.session import get_session

router = APIRouter(prefix="/runs", tags=["runs"])


class StartRunRequest(BaseModel):
    brand_id: UUID
    brief: str = Field(min_length=10, max_length=4000)


class StartRunResponse(BaseModel):
    run_id: UUID


class DraftOut(BaseModel):
    id: UUID
    channel: str
    iteration: int
    content: str
    structured: dict | None
    ai_tells_score: float | None
    brand_voice_score: float | None
    ai_tells_findings: dict | None
    critic_notes: str | None
    is_final: bool
    created_at: str


class NodeOut(BaseModel):
    id: UUID
    node_name: str
    status: str
    started_at: str
    finished_at: str | None
    latency_ms: int
    error: str | None
    llm_call_count: int


class RunOut(BaseModel):
    id: UUID
    brand_id: UUID
    brief_text: str
    status: str
    started_at: str
    finished_at: str | None
    total_cost_usd: float
    total_tokens: int
    total_latency_ms: int
    error: str | None
    drafts: list[DraftOut]
    nodes: list[NodeOut]


class LlmCallOut(BaseModel):
    id: UUID
    node_id: UUID | None
    node_name: str | None
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: int
    attempt: int
    fallback_from: str | None
    error: str | None
    started_at: str
    prompt: dict | None
    response: dict | None


class NodeWithCallsOut(NodeOut):
    llm_calls: list[LlmCallOut]


class AuditOut(BaseModel):
    run: RunOut
    nodes: list[NodeWithCallsOut]


def _iso(dt) -> str | None:
    return dt.isoformat() if dt is not None else None


@router.post("", response_model=StartRunResponse, status_code=201)
async def create_run(
    payload: StartRunRequest, session: AsyncSession = Depends(get_session)
) -> StartRunResponse:
    brand = (
        await session.execute(select(Brand).where(Brand.id == payload.brand_id))
    ).scalar_one_or_none()
    if brand is None:
        raise HTTPException(404, "brand not found")
    run_id = await start_run(brand_id=payload.brand_id, brief_text=payload.brief)
    return StartRunResponse(run_id=run_id)


@router.get("/{run_id}", response_model=RunOut)
async def get_run(run_id: UUID, session: AsyncSession = Depends(get_session)) -> RunOut:
    run = (
        await session.execute(
            select(Run)
            .where(Run.id == run_id)
            .options(
                selectinload(Run.drafts),
                selectinload(Run.nodes).selectinload(RunNode.llm_calls),
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "run not found")

    drafts = [
        DraftOut(
            id=d.id,
            channel=d.channel,
            iteration=d.iteration,
            content=d.content,
            structured=d.structured,
            ai_tells_score=d.ai_tells_score,
            brand_voice_score=d.brand_voice_score,
            ai_tells_findings=d.ai_tells_findings,
            critic_notes=d.critic_notes,
            is_final=d.is_final,
            created_at=_iso(d.created_at) or "",
        )
        for d in sorted(run.drafts, key=lambda x: (x.channel, x.iteration))
    ]
    nodes = [
        NodeOut(
            id=n.id,
            node_name=n.node_name,
            status=n.status,
            started_at=_iso(n.started_at) or "",
            finished_at=_iso(n.finished_at),
            latency_ms=n.latency_ms,
            error=n.error,
            llm_call_count=len(n.llm_calls),
        )
        for n in sorted(run.nodes, key=lambda x: x.started_at)
    ]
    return RunOut(
        id=run.id,
        brand_id=run.brand_id,
        brief_text=run.brief_text,
        status=run.status,
        started_at=_iso(run.started_at) or "",
        finished_at=_iso(run.finished_at),
        total_cost_usd=run.total_cost_usd,
        total_tokens=run.total_tokens,
        total_latency_ms=run.total_latency_ms,
        error=run.error,
        drafts=drafts,
        nodes=nodes,
    )


@router.get("/{run_id}/audit", response_model=AuditOut)
async def audit(run_id: UUID, session: AsyncSession = Depends(get_session)) -> AuditOut:
    run_out = await get_run(run_id, session)
    rows = (
        (
            await session.execute(
                select(LlmCall, RunNode.node_name)
                .outerjoin(RunNode, RunNode.id == LlmCall.node_id)
                .where(LlmCall.run_id == run_id)
                .order_by(LlmCall.started_at)
            )
        ).all()
    )
    by_node: dict[UUID | None, list[LlmCallOut]] = {}
    for call, node_name in rows:
        by_node.setdefault(call.node_id, []).append(
            LlmCallOut(
                id=call.id,
                node_id=call.node_id,
                node_name=node_name,
                provider=call.provider,
                model=call.model,
                prompt_tokens=call.prompt_tokens,
                completion_tokens=call.completion_tokens,
                cost_usd=call.cost_usd,
                latency_ms=call.latency_ms,
                attempt=call.attempt,
                fallback_from=call.fallback_from,
                error=call.error,
                started_at=_iso(call.started_at) or "",
                prompt=call.prompt,
                response=call.response,
            )
        )
    nodes_with_calls = [
        NodeWithCallsOut(**n.model_dump(), llm_calls=by_node.get(n.id, []))
        for n in run_out.nodes
    ]
    return AuditOut(run=run_out, nodes=nodes_with_calls)


@router.get("/{run_id}/stream")
async def stream(run_id: UUID) -> EventSourceResponse:
    queue = events.get(run_id)
    if queue is None:
        raise HTTPException(404, "run not found or already finished")

    async def gen() -> AsyncIterator[dict]:
        try:
            while True:
                ev = await asyncio.wait_for(queue.get(), timeout=180)
                if ev is None:
                    break
                yield {"data": json.dumps(ev)}
        except asyncio.TimeoutError:
            yield {"data": json.dumps({"type": "stream_timeout"})}

    return EventSourceResponse(gen(), media_type="text/event-stream")
