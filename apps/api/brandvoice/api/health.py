"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.config import get_settings
from brandvoice.db.session import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/ready")
async def ready(session: AsyncSession = Depends(get_session)) -> dict:
    settings = get_settings()
    db_ok = False
    db_error: str | None = None
    try:
        result = await session.execute(text("SELECT 1"))
        db_ok = result.scalar_one() == 1
    except Exception as exc:  # pragma: no cover - surfaced to caller
        db_error = str(exc)

    return {
        "status": "ok" if db_ok else "degraded",
        "db": {"connected": db_ok, "error": db_error},
        "providers": {
            "openai": settings.has_openai,
            "anthropic": settings.has_anthropic,
            "primary": settings.primary_provider if (settings.has_openai or settings.has_anthropic) else None,
        },
        "version": "0.1.0",
    }
