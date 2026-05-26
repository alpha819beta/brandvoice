"""Agent state passed between LangGraph nodes."""

from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from brandvoice.agent.schemas import (
    BriefSpec,
    ChannelPlan,
)


class DraftAttempt(TypedDict):
    iteration: int
    content: str
    structured: dict | None
    ai_tells_score: float | None
    brand_voice_score: float | None
    ai_tells_findings: dict | None
    brand_voice_findings: dict | None
    critic_notes: str | None


class AgentState(TypedDict, total=False):
    run_id: UUID
    brand_id: UUID
    brief_text: str
    brief: BriefSpec
    retrieved: list[dict]            # serialized RetrievedChunk
    plan: ChannelPlan
    drafts: dict[str, list[DraftAttempt]]   # channel -> [iterations]
    iteration: int
    error: str | None
