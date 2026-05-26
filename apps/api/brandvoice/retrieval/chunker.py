"""Text chunking by sentence, with overlap."""

from __future__ import annotations

import re

import tiktoken

_ENC = tiktoken.get_encoding("cl100k_base")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"\'(])")


def count_tokens(text: str) -> int:
    return len(_ENC.encode(text))


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = _SENT_SPLIT.split(text)
    return [p.strip() for p in parts if p.strip()]


def chunk_text(
    text: str,
    *,
    target_tokens: int = 220,
    overlap_sentences: int = 1,
) -> list[str]:
    """Sentence-aware chunker: pack sentences up to ~target_tokens, sliding overlap."""
    sentences = split_sentences(text)
    if not sentences:
        return []

    chunks: list[str] = []
    cur: list[str] = []
    cur_tokens = 0
    for s in sentences:
        s_tokens = count_tokens(s)
        if cur and cur_tokens + s_tokens > target_tokens:
            chunks.append(" ".join(cur))
            if overlap_sentences > 0:
                cur = cur[-overlap_sentences:]
                cur_tokens = sum(count_tokens(x) for x in cur)
            else:
                cur = []
                cur_tokens = 0
        cur.append(s)
        cur_tokens += s_tokens

    if cur:
        chunks.append(" ".join(cur))
    return chunks
