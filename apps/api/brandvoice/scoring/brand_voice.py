"""Brand-voice scorer: centroid cosine + style-feature distance + LLM judge."""

from __future__ import annotations

import math
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent.prompts import SYSTEM_BRAND_VOICE_JUDGE, render_brand_passages
from brandvoice.agent.schemas import BrandVoiceVerdict
from brandvoice.db.models import BrandVoiceProfile
from brandvoice.providers import LlmMessage, get_router
from brandvoice.providers.types import CallContext
from brandvoice.retrieval.style import style_features


def _cosine(a: list[float], b: list[float]) -> float:
    av = np.array(a, dtype=np.float32)
    bv = np.array(b, dtype=np.float32)
    denom = float(np.linalg.norm(av) * np.linalg.norm(bv))
    if denom == 0:
        return 0.0
    return float(np.dot(av, bv) / denom)


def _feature_similarity(draft: dict, brand: dict) -> float:
    """Compare key style features; return 0-1 (1 = identical, 0 = far apart)."""
    if not brand:
        return 0.5
    keys = ["avg_sentence_len", "stdev_sentence_len", "em_dash_per_100w", "bullet_density"]
    diffs = []
    for k in keys:
        a = draft.get(k, 0) or 0
        b = brand.get(k, 0) or 0
        if max(abs(a), abs(b)) == 0:
            diffs.append(0)
            continue
        diffs.append(abs(a - b) / max(abs(a), abs(b), 1.0))
    avg_diff = sum(diffs) / len(diffs)
    return max(0.0, 1.0 - min(1.0, avg_diff))


async def score_brand_voice(
    text: str,
    *,
    brand_id: UUID,
    retrieved_passages: list[dict],
    session: AsyncSession,
    context: CallContext,
) -> tuple[float, dict]:
    router = get_router()

    # 1. Embed the draft and compare to brand centroid.
    profile = (
        await session.execute(
            select(BrandVoiceProfile).where(BrandVoiceProfile.brand_id == brand_id)
        )
    ).scalar_one_or_none()

    cos = 0.5
    if profile is not None:
        vecs, _, _ = await router.embed(texts=[text])
        cos = max(0.0, min(1.0, _cosine(vecs[0], list(profile.centroid))))

    feat_sim = (
        _feature_similarity(style_features(text), dict(profile.style_features))
        if profile is not None
        else 0.5
    )

    # 2. LLM judge against retrieved passages.
    msgs = [
        LlmMessage(role="system", content=SYSTEM_BRAND_VOICE_JUDGE),
        LlmMessage(
            role="user",
            content=(
                f"Brand passages:\n{render_brand_passages(retrieved_passages)}\n\n"
                f"Draft to evaluate:\n{text}"
            ),
        ),
    ]
    result = await router.chat(
        messages=msgs,
        schema=BrandVoiceVerdict,
        cheap=True,
        temperature=0.0,
        max_tokens=600,
        session=session,
        context=context,
    )
    verdict: BrandVoiceVerdict = result.data

    final = round(0.4 * cos + 0.2 * feat_sim + 0.4 * verdict.score, 3)
    return final, {
        "score": final,
        "cosine": round(cos, 3),
        "feature_similarity": round(feat_sim, 3),
        "judge_score": round(verdict.score, 3),
        "notes": verdict.notes,
        "suggestions": verdict.suggestions,
    }
