"""Pydantic schemas for structured LLM outputs and agent state."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class BriefSpec(BaseModel):
    topic: str
    angle: str = Field(description="A sharp, opinionated angle on the topic.")
    audience: str = Field(description="One-line description of the audience.")
    tone_hints: list[str] = Field(default_factory=list)
    must_include: list[str] = Field(default_factory=list)
    must_avoid: list[str] = Field(default_factory=list)


class ChannelOutline(BaseModel):
    hook: str
    key_points: list[str]
    cta: str


class ChannelPlan(BaseModel):
    linkedin: ChannelOutline
    reel: ChannelOutline


class ReelScript(BaseModel):
    hook: str = Field(description="The first 2-3 seconds. One short sentence.")
    beats: list[str] = Field(
        description="3 to 5 scene beats. Each is one short, spoken sentence."
    )
    on_screen_text: list[str] = Field(
        description="Short on-screen text overlays, one per beat."
    )
    cta: str


class TellFlag(BaseModel):
    span: str = Field(description="The exact phrase from the draft that triggers this.")
    reason: str
    severity: Literal["low", "medium", "high"]


class AiTellsVerdict(BaseModel):
    score: float = Field(ge=0, le=1, description="0=very AI-sounding, 1=very human.")
    flags: list[TellFlag]
    rewrite_hints: list[str]


class BrandVoiceVerdict(BaseModel):
    score: float = Field(ge=0, le=1)
    notes: str
    suggestions: list[str]
