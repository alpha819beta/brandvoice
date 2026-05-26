"""Run kickoff: spawn an async task, manage the per-run event queue."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent import events
from brandvoice.agent.graph import run_graph
from brandvoice.agent.state import AgentState
from brandvoice.db.models import Run
from brandvoice.db.session import SessionLocal

log = logging.getLogger("brandvoice.runner")


async def start_run(*, brand_id: UUID, brief_text: str) -> UUID:
    """Create the Run row, register the event queue, kick off the agent task."""
    async with SessionLocal() as session:
        run = Run(brand_id=brand_id, brief_text=brief_text, status="running")
        session.add(run)
        await session.commit()
        await session.refresh(run)
        run_id = run.id

    events.register(run_id)
    asyncio.create_task(_drive(run_id=run_id, brand_id=brand_id, brief_text=brief_text))
    return run_id


async def _drive(*, run_id: UUID, brand_id: UUID, brief_text: str) -> None:
    await events.publish(run_id, {"type": "run_started", "run_id": str(run_id)})
    try:
        async with SessionLocal() as session:
            state: AgentState = {
                "run_id": run_id,
                "brand_id": brand_id,
                "brief_text": brief_text,
                "iteration": 0,
                "drafts": {},
            }
            await run_graph(state, session=session)
            await session.commit()
    except Exception as e:
        log.exception("run %s failed", run_id)
        try:
            async with SessionLocal() as session:
                run = (
                    await session.execute(select(Run).where(Run.id == run_id))
                ).scalar_one_or_none()
                if run is not None:
                    run.status = "failed"
                    run.error = str(e)
                    run.finished_at = datetime.now(timezone.utc)
                    await session.commit()
        finally:
            await events.publish(run_id, {"type": "run_failed", "error": str(e)})
    finally:
        await events.close(run_id)
