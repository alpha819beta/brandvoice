"""Eval endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.db.models import EvalRun
from brandvoice.db.session import get_session

router = APIRouter(prefix="/evals", tags=["evals"])


class EvalRunOut(BaseModel):
    id: UUID
    ran_at: datetime
    prompt_version: str
    results_md: str
    summary: dict


@router.get("/latest", response_model=EvalRunOut | None)
async def latest(session: AsyncSession = Depends(get_session)) -> EvalRunOut | None:
    row = (
        await session.execute(
            select(EvalRun).order_by(EvalRun.ran_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    return EvalRunOut(
        id=row.id,
        ran_at=row.ran_at,
        prompt_version=row.prompt_version,
        results_md=row.results_md,
        summary=row.summary,
    )


@router.get("", response_model=list[EvalRunOut])
async def list_evals(
    limit: int = 20, session: AsyncSession = Depends(get_session)
) -> list[EvalRunOut]:
    rows = (
        (
            await session.execute(
                select(EvalRun).order_by(EvalRun.ran_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [
        EvalRunOut(
            id=r.id,
            ran_at=r.ran_at,
            prompt_version=r.prompt_version,
            results_md=r.results_md,
            summary=r.summary,
        )
        for r in rows
    ]
