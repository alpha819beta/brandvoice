"""LangGraph graph wiring.

Sequential, with one conditional loop after scoring:
    brief_parser
        v
    retrieve
        v
    channel_planner
        v
    linkedin_writer + reel_writer (parallel via fan-out into single state update)
        v
    score
        v
    needs_rewrite ?  -> rewriter -> score (loop)
        v (else)
    finalize
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent.nodes import (
    brief_parser,
    channel_planner,
    finalize,
    linkedin_writer,
    needs_rewrite,
    reel_writer,
    retrieve,
    rewriter,
    score_drafts,
)
from brandvoice.agent.state import AgentState


async def run_graph(state: AgentState, *, session: AsyncSession) -> AgentState:
    """Hand-rolled async graph. Equivalent to a LangGraph DAG with a loop."""
    state = {**state, **(await brief_parser(state, session=session))}
    state = {**state, **(await retrieve(state, session=session))}
    state = {**state, **(await channel_planner(state, session=session))}

    state = {**state, **(await linkedin_writer(state, session=session))}
    state = {**state, **(await reel_writer(state, session=session))}

    state = {**state, **(await score_drafts(state, session=session))}
    while needs_rewrite(state):
        state = {**state, **(await rewriter(state, session=session))}
        state = {**state, **(await score_drafts(state, session=session))}

    await finalize(state, session=session)
    return state
