"""Lightweight stylometric features used by both ingest (for voice profile) and scoring."""

from __future__ import annotations

import re
import statistics

HEDGE_PHRASES = [
    "it's worth noting",
    "in today's fast-paced",
    "delve into",
    "tapestry",
    "in the realm of",
    "navigate the landscape",
    "harness the power",
    "leverage the power",
    "unlock the potential",
    "in an era where",
    "in a world where",
    "ever-evolving",
    "game-changer",
    "paradigm shift",
    "synergy",
    "robust",
    "seamless",
    "cutting-edge",
]

AI_OPENERS = [
    "in today's",
    "in an era",
    "in a world",
    "in the rapidly",
    "as we navigate",
    "in this article",
    "in this post",
]


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p for p in parts if p.strip()]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z']+", text.lower())


def style_features(text: str) -> dict:
    """Numeric stylometric snapshot used for brand-voice similarity + AI-tells rules."""
    if not text or not text.strip():
        return {
            "sentence_count": 0,
            "word_count": 0,
            "avg_sentence_len": 0,
            "stdev_sentence_len": 0,
            "em_dash_per_100w": 0,
            "hedge_per_100w": 0,
            "tricolon_per_100w": 0,
            "bullet_density": 0,
            "ai_opener": 0,
            "exclamation_per_100w": 0,
            "rhetorical_question_per_100w": 0,
        }

    sents = _sentences(text)
    words = _tokens(text)
    n_words = max(1, len(words))
    n_sents = max(1, len(sents))
    sent_lens = [len(_tokens(s)) for s in sents] or [0]

    em_dashes = text.count("—") + text.count(" -- ")
    hedge_hits = sum(text.lower().count(h) for h in HEDGE_PHRASES)
    tricolon_hits = len(
        re.findall(
            r"\b\w+\s*,\s*\w+\s*,\s*and\s+\w+\b",
            text,
            flags=re.IGNORECASE,
        )
    )
    bullet_lines = sum(1 for ln in text.splitlines() if re.match(r"\s*[-*•]\s+", ln))
    total_lines = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    bullet_density = bullet_lines / total_lines

    first_sent = sents[0].lower() if sents else ""
    ai_opener = 1 if any(first_sent.startswith(o) for o in AI_OPENERS) else 0

    exclamations = text.count("!")
    rhetoricals = sum(1 for s in sents if s.strip().endswith("?"))

    return {
        "sentence_count": len(sents),
        "word_count": len(words),
        "avg_sentence_len": statistics.mean(sent_lens),
        "stdev_sentence_len": statistics.pstdev(sent_lens) if len(sent_lens) > 1 else 0,
        "em_dash_per_100w": em_dashes * 100 / n_words,
        "hedge_per_100w": hedge_hits * 100 / n_words,
        "tricolon_per_100w": tricolon_hits * 100 / n_words,
        "bullet_density": bullet_density,
        "ai_opener": ai_opener,
        "exclamation_per_100w": exclamations * 100 / n_words,
        "rhetorical_question_per_100w": rhetoricals * 100 / n_sents,
    }


def aggregate_features(per_doc: list[dict]) -> dict:
    """Average features across the corpus to produce a brand-style baseline."""
    if not per_doc:
        return {}
    keys = per_doc[0].keys()
    out: dict[str, float] = {}
    for k in keys:
        vals = [d.get(k, 0) or 0 for d in per_doc]
        out[k] = sum(vals) / len(vals)
    return out
