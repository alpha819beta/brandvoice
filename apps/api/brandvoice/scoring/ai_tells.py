"""AI-tells detector: rules + LLM judge.

Final score = 0.5 * rule_score + 0.5 * judge_score (both 0-1, higher = more human).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent.prompts import SYSTEM_AI_TELLS_JUDGE
from brandvoice.agent.schemas import AiTellsVerdict, TellFlag
from brandvoice.providers import LlmMessage, get_router
from brandvoice.providers.types import CallContext
from brandvoice.retrieval.style import HEDGE_PHRASES, style_features


def _rule_score(text: str) -> tuple[float, list[TellFlag]]:
    """Quick rule-based score (no LLM). Higher = more human."""
    feats = style_features(text)
    flags: list[TellFlag] = []
    penalty = 0.0

    if feats["em_dash_per_100w"] > 1.5:
        penalty += 0.15
        flags.append(
            TellFlag(
                span="em-dash density",
                reason=f"{feats['em_dash_per_100w']:.1f} em-dashes per 100 words.",
                severity="medium",
            )
        )

    if feats["hedge_per_100w"] > 0.5:
        penalty += 0.20
        present = [h for h in HEDGE_PHRASES if h in text.lower()]
        flags.append(
            TellFlag(
                span=", ".join(present[:5]) or "AI hedge phrases",
                reason="Presence of formulaic AI phrases.",
                severity="high",
            )
        )

    if feats["tricolon_per_100w"] > 0.8:
        penalty += 0.10
        flags.append(
            TellFlag(
                span="parallel tricolon",
                reason="Repeated 'X, Y, and Z' parallel structures.",
                severity="medium",
            )
        )

    if feats["bullet_density"] > 0.45:
        penalty += 0.10
        flags.append(
            TellFlag(
                span="bullet-heavy",
                reason=f"{feats['bullet_density']:.0%} of lines are bullets.",
                severity="low",
            )
        )

    if feats["ai_opener"]:
        penalty += 0.15
        flags.append(
            TellFlag(
                span="opening sentence",
                reason="Starts with an AI-cliché opener (e.g., 'In today's...').",
                severity="high",
            )
        )

    # Reward varied sentence length (proxy for human rhythm).
    if feats["stdev_sentence_len"] < 3 and feats["sentence_count"] > 3:
        penalty += 0.10
        flags.append(
            TellFlag(
                span="sentence rhythm",
                reason="Sentences are uniformly long; human writing varies.",
                severity="medium",
            )
        )

    score = max(0.0, 1.0 - penalty)
    return score, flags


async def judge_score(
    text: str,
    *,
    session: AsyncSession,
    context: CallContext,
) -> AiTellsVerdict:
    router = get_router()
    msgs = [
        LlmMessage(role="system", content=SYSTEM_AI_TELLS_JUDGE),
        LlmMessage(role="user", content=f"Draft to evaluate:\n\n{text}"),
    ]
    result = await router.chat(
        messages=msgs,
        schema=AiTellsVerdict,
        cheap=True,
        temperature=0.0,
        max_tokens=900,
        session=session,
        context=context,
    )
    return result.data


async def score_ai_tells(
    text: str,
    *,
    session: AsyncSession,
    context: CallContext,
) -> tuple[float, dict]:
    rule_score, rule_flags = _rule_score(text)
    verdict = await judge_score(text, session=session, context=context)
    final = round(0.5 * rule_score + 0.5 * verdict.score, 3)

    findings = {
        "score": final,
        "rule_score": round(rule_score, 3),
        "judge_score": round(verdict.score, 3),
        "flags": [f.model_dump() for f in (rule_flags + verdict.flags)],
        "rewrite_hints": verdict.rewrite_hints,
    }
    return final, findings
