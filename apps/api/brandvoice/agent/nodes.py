"""LangGraph node implementations.

Each node:
  1. opens a RunNode row,
  2. publishes node_started / node_finished events,
  3. updates AgentState,
  4. records all LLM calls via the ProviderRouter (which writes llm_calls).
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent import events
from brandvoice.agent.prompts import (
    SYSTEM_BRIEF_PARSER,
    SYSTEM_CHANNEL_PLANNER,
    SYSTEM_LINKEDIN_WRITER,
    SYSTEM_REEL_WRITER,
    SYSTEM_REWRITER,
    render_brand_passages,
)
from brandvoice.agent.schemas import (
    BriefSpec,
    ChannelPlan,
    ReelScript,
)
from brandvoice.agent.state import AgentState
from brandvoice.config import get_settings
from brandvoice.db.models import Draft, Run, RunNode
from brandvoice.providers import LlmMessage, get_router
from brandvoice.providers.types import CallContext
from brandvoice.retrieval.hybrid import HybridRetriever
from brandvoice.scoring.ai_tells import score_ai_tells
from brandvoice.scoring.brand_voice import score_brand_voice

log = logging.getLogger("brandvoice.agent")


@asynccontextmanager
async def _node(session: AsyncSession, state: AgentState, name: str):
    started = time.perf_counter()
    node = RunNode(run_id=state["run_id"], node_name=name, status="running")
    session.add(node)
    await session.flush()
    await events.publish(state["run_id"], {"type": "node_started", "node": name})
    try:
        yield node
        node.status = "completed"
        node.finished_at = datetime.now(timezone.utc)
        node.latency_ms = int((time.perf_counter() - started) * 1000)
        await session.flush()
        await events.publish(
            state["run_id"],
            {"type": "node_finished", "node": name, "latency_ms": node.latency_ms},
        )
    except Exception as e:
        node.status = "failed"
        node.error = str(e)
        node.finished_at = datetime.now(timezone.utc)
        node.latency_ms = int((time.perf_counter() - started) * 1000)
        await session.flush()
        await events.publish(
            state["run_id"], {"type": "node_failed", "node": name, "error": str(e)}
        )
        raise


def _ctx(state: AgentState, node: RunNode) -> CallContext:
    return CallContext(run_id=state["run_id"], node_id=node.id, role=node.node_name)


# --------------------------------------------------------------------------- #
# Nodes
# --------------------------------------------------------------------------- #


async def brief_parser(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "brief_parser") as node:
        router = get_router()
        msgs = [
            LlmMessage(role="system", content=SYSTEM_BRIEF_PARSER),
            LlmMessage(role="user", content=state["brief_text"]),
        ]
        result = await router.chat(
            messages=msgs,
            schema=BriefSpec,
            temperature=0.2,
            max_tokens=600,
            session=session,
            context=_ctx(state, node),
        )
        brief: BriefSpec = result.data
        node.input = {"brief_text": state["brief_text"]}
        node.output = brief.model_dump()
        return {"brief": brief}


async def retrieve(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "retrieve") as node:
        retriever = await HybridRetriever.for_brand(session, state["brand_id"])
        query = f"{state['brief'].topic}. {state['brief'].angle}"
        hits = await retriever.retrieve(
            query, session=session, brand_id=state["brand_id"], top_k=8
        )
        retrieved = [
            {
                "id": str(h.id),
                "text": h.text,
                "rrf": h.rrf_score,
                "dense": h.dense_score,
                "bm25": h.bm25_score,
            }
            for h in hits
        ]
        node.input = {"query": query}
        node.output = {"hits": [{"id": r["id"], "rrf": r["rrf"]} for r in retrieved]}
        return {"retrieved": retrieved}


async def channel_planner(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "channel_planner") as node:
        router = get_router()
        passages = render_brand_passages(state.get("retrieved", []))
        user = (
            f"Brief:\n{state['brief'].model_dump_json(indent=2)}\n\n"
            f"Brand passages:\n{passages}"
        )
        msgs = [
            LlmMessage(role="system", content=SYSTEM_CHANNEL_PLANNER),
            LlmMessage(role="user", content=user),
        ]
        result = await router.chat(
            messages=msgs,
            schema=ChannelPlan,
            temperature=0.4,
            max_tokens=1000,
            session=session,
            context=_ctx(state, node),
        )
        plan: ChannelPlan = result.data
        node.output = plan.model_dump()
        return {"plan": plan}


async def linkedin_writer(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "linkedin_writer") as node:
        router = get_router()
        passages = render_brand_passages(state.get("retrieved", []))
        outline = state["plan"].linkedin
        critic_block = _critic_block(state, "linkedin")
        user = (
            f"Brand passages:\n{passages}\n\n"
            f"Brief:\n{state['brief'].model_dump_json(indent=2)}\n\n"
            f"LinkedIn outline:\n{outline.model_dump_json(indent=2)}\n\n"
            f"{critic_block}"
            "Write the LinkedIn post now. Return ONLY the post text."
        )
        msgs = [
            LlmMessage(role="system", content=SYSTEM_LINKEDIN_WRITER),
            LlmMessage(role="user", content=user),
        ]
        result = await router.chat(
            messages=msgs,
            temperature=0.75,
            max_tokens=900,
            session=session,
            context=_ctx(state, node),
        )
        text = str(result.data).strip()
        node.output = {"chars": len(text)}
        return _append_draft(state, "linkedin", text, structured=None)


async def reel_writer(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "reel_writer") as node:
        router = get_router()
        passages = render_brand_passages(state.get("retrieved", []))
        outline = state["plan"].reel
        critic_block = _critic_block(state, "reel")
        user = (
            f"Brand passages:\n{passages}\n\n"
            f"Brief:\n{state['brief'].model_dump_json(indent=2)}\n\n"
            f"Reel outline:\n{outline.model_dump_json(indent=2)}\n\n"
            f"{critic_block}"
        )
        msgs = [
            LlmMessage(role="system", content=SYSTEM_REEL_WRITER),
            LlmMessage(role="user", content=user),
        ]
        result = await router.chat(
            messages=msgs,
            schema=ReelScript,
            temperature=0.75,
            max_tokens=900,
            session=session,
            context=_ctx(state, node),
        )
        script: ReelScript = result.data
        flat = _format_reel(script)
        node.output = {"chars": len(flat)}
        return _append_draft(state, "reel", flat, structured=script.model_dump())


async def score_drafts(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "score") as node:
        retrieved = state.get("retrieved", [])
        out: dict[str, list] = {}
        for channel, drafts in state.get("drafts", {}).items():
            current = drafts[-1]
            ai_score, ai_findings = await score_ai_tells(
                current["content"], session=session, context=_ctx(state, node)
            )
            bv_score, bv_findings = await score_brand_voice(
                current["content"],
                brand_id=state["brand_id"],
                retrieved_passages=retrieved,
                session=session,
                context=_ctx(state, node),
            )
            current["ai_tells_score"] = ai_score
            current["brand_voice_score"] = bv_score
            current["ai_tells_findings"] = ai_findings
            current["brand_voice_findings"] = bv_findings
            current["critic_notes"] = bv_findings.get("notes", "")
            out[channel] = drafts
            await events.publish(
                state["run_id"],
                {
                    "type": "score",
                    "channel": channel,
                    "iteration": current["iteration"],
                    "ai_tells_score": ai_score,
                    "brand_voice_score": bv_score,
                },
            )
            await events.publish(
                state["run_id"],
                {
                    "type": "draft",
                    "channel": channel,
                    "iteration": current["iteration"],
                    "content": current["content"],
                    "ai_tells_score": ai_score,
                    "brand_voice_score": bv_score,
                },
            )
        node.output = {
            channel: {
                "ai": drafts[-1]["ai_tells_score"],
                "bv": drafts[-1]["brand_voice_score"],
            }
            for channel, drafts in out.items()
        }
        return {"drafts": out}


async def rewriter(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "rewriter") as node:
        router = get_router()
        passages = render_brand_passages(state.get("retrieved", []))
        new_drafts = dict(state.get("drafts", {}))
        for channel, drafts in new_drafts.items():
            current = drafts[-1]
            ai_findings = current.get("ai_tells_findings") or {}
            bv_findings = current.get("brand_voice_findings") or {}
            user = (
                f"Channel: {channel}\n\n"
                f"Brand voice exemplars (use these to anchor tone, vocabulary, rhythm):\n"
                f"{passages}\n\n"
                f"Previous draft (current AI-tells={current.get('ai_tells_score')}, "
                f"brand-voice={current.get('brand_voice_score')}):\n{current['content']}\n\n"
                f"AI-tells findings — address every flagged span:\n"
                f"{json.dumps(ai_findings, indent=2)}\n\n"
                f"Brand-voice notes: {bv_findings.get('notes') or ''}\n\n"
                f"Brand-voice suggestions — apply each:\n"
                f"{json.dumps(bv_findings.get('suggestions', []), indent=2)}\n\n"
                "Make minimal surgical edits. Do NOT rewrite from scratch. "
                "Preserve the core argument and any must_include items. "
                "Output ONLY the new draft text."
            )
            msgs = [
                LlmMessage(role="system", content=SYSTEM_REWRITER),
                LlmMessage(role="user", content=user),
            ]
            result = await router.chat(
                messages=msgs,
                temperature=0.5,
                max_tokens=900,
                session=session,
                context=_ctx(state, node),
            )
            text = str(result.data).strip()
            drafts.append(
                {
                    "iteration": current["iteration"] + 1,
                    "content": text,
                    "structured": None,
                    "ai_tells_score": None,
                    "brand_voice_score": None,
                    "ai_tells_findings": None,
                    "brand_voice_findings": None,
                    "critic_notes": None,
                }
            )
        node.output = {"channels": list(new_drafts.keys())}
        return {"drafts": new_drafts, "iteration": state.get("iteration", 0) + 1}


async def finalize(state: AgentState, *, session: AsyncSession) -> AgentState:
    async with _node(session, state, "finalize") as node:
        run = (await session.execute(select(Run).where(Run.id == state["run_id"]))).scalar_one()
        # Persist all drafts; mark the BEST iteration of each channel as final.
        total_cost = 0.0
        total_tokens = 0
        total_latency = 0
        for channel, drafts in state.get("drafts", {}).items():
            if not drafts:
                continue
            scored = [(i, _combined_score(d)) for i, d in enumerate(drafts)]
            best_idx, _best_val = max(scored, key=lambda x: x[1])
            for i, d in enumerate(drafts):
                row = Draft(
                    run_id=run.id,
                    channel=channel,
                    iteration=d["iteration"],
                    content=d["content"],
                    structured=d.get("structured"),
                    ai_tells_score=d.get("ai_tells_score"),
                    brand_voice_score=d.get("brand_voice_score"),
                    ai_tells_findings=d.get("ai_tells_findings"),
                    critic_notes=d.get("critic_notes"),
                    is_final=(i == best_idx),
                )
                session.add(row)

        # Recompute totals from llm_calls.
        from brandvoice.db.models import LlmCall  # local to avoid circulars

        llm_rows = (
            (await session.execute(select(LlmCall).where(LlmCall.run_id == run.id)))
            .scalars()
            .all()
        )
        for c in llm_rows:
            total_cost += c.cost_usd or 0
            total_tokens += (c.prompt_tokens or 0) + (c.completion_tokens or 0)
            total_latency += c.latency_ms or 0

        run.total_cost_usd = total_cost
        run.total_tokens = total_tokens
        run.total_latency_ms = total_latency
        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        await session.flush()

        node.output = {
            "total_cost_usd": total_cost,
            "total_tokens": total_tokens,
            "total_latency_ms": total_latency,
        }
        await events.publish(
            state["run_id"],
            {
                "type": "run_completed",
                "total_cost_usd": total_cost,
                "total_latency_ms": total_latency,
            },
        )
        return {}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _append_draft(
    state: AgentState, channel: str, content: str, *, structured: dict | None
) -> AgentState:
    drafts = dict(state.get("drafts", {}))
    drafts.setdefault(channel, [])
    iteration = drafts[channel][-1]["iteration"] + 1 if drafts[channel] else 0
    drafts[channel].append(
        {
            "iteration": iteration,
            "content": content,
            "structured": structured,
            "ai_tells_score": None,
            "brand_voice_score": None,
            "ai_tells_findings": None,
            "brand_voice_findings": None,
            "critic_notes": None,
        }
    )
    return {"drafts": drafts}


def _combined_score(d: dict) -> float:
    """Equal-weight combination used for picking the best iteration + early stop."""
    ai = d.get("ai_tells_score")
    bv = d.get("brand_voice_score")
    if ai is None or bv is None:
        return 0.0
    return 0.5 * ai + 0.5 * bv


def _critic_block(state: AgentState, channel: str) -> str:
    drafts = state.get("drafts", {}).get(channel) or []
    if not drafts:
        return ""
    last = drafts[-1]
    if last.get("ai_tells_findings") is None and not last.get("critic_notes"):
        return ""
    return (
        "Critic findings on the previous draft (must address):\n"
        f"{json.dumps(last.get('ai_tells_findings') or {}, indent=2)}\n\n"
        f"Brand-voice notes: {last.get('critic_notes') or ''}\n\n"
    )


def _format_reel(script: ReelScript) -> str:
    lines = [f"HOOK: {script.hook}", ""]
    for i, (beat, ost) in enumerate(zip(script.beats, script.on_screen_text), 1):
        lines.append(f"BEAT {i}: {beat}")
        lines.append(f"  ON-SCREEN: {ost}")
    lines.append("")
    lines.append(f"CTA: {script.cta}")
    return "\n".join(lines)


def needs_rewrite(state: AgentState) -> bool:
    """Continue rewriting only if (a) at least one channel is below threshold AND
    (b) the last rewrite actually improved at least one channel's combined score.
    Otherwise stop and let `finalize` pick the best iteration so far.
    """
    settings = get_settings()
    if state.get("iteration", 0) >= settings.agent_max_rewrite_iterations:
        return False
    drafts = state.get("drafts", {})
    if not drafts:
        return False

    any_below = False
    for channel, attempts in drafts.items():
        if not attempts:
            continue
        last = attempts[-1]
        ai = last.get("ai_tells_score")
        bv = last.get("brand_voice_score")
        if ai is None or bv is None:
            return False
        if ai < settings.ai_tells_threshold or bv < settings.brand_voice_threshold:
            any_below = True

    if not any_below:
        return False

    # Past first scoring pass: require forward progress on at least one channel.
    if state.get("iteration", 0) > 0:
        improved = False
        for channel, attempts in drafts.items():
            if len(attempts) >= 2:
                cur = _combined_score(attempts[-1])
                prev = _combined_score(attempts[-2])
                if cur > prev + 0.01:
                    improved = True
                    break
        if not improved:
            return False

    return True
