"""Hybrid retrieval: BM25 (in-memory per brand) + pgvector dense + RRF merge."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.db.models import BrandChunk
from brandvoice.providers import get_router


@dataclass
class RetrievedChunk:
    id: UUID
    text: str
    dense_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float = 0.0


_TOK = re.compile(r"[A-Za-z0-9']+")


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOK.findall(text)]


class HybridRetriever:
    """Per-request retriever. Build once per query for a given brand."""

    @classmethod
    async def for_brand(cls, session: AsyncSession, brand_id: UUID) -> "HybridRetriever":
        rows = (
            (await session.execute(select(BrandChunk).where(BrandChunk.brand_id == brand_id)))
            .scalars()
            .all()
        )
        return cls(rows)

    def __init__(self, chunks: list[BrandChunk]) -> None:
        self.chunks = chunks
        self._tokens = [_tokenize(c.text) for c in chunks]
        self._bm25 = BM25Okapi(self._tokens) if self._tokens else None

    async def retrieve(
        self,
        query: str,
        *,
        session: AsyncSession,
        brand_id: UUID,
        top_k: int = 8,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]:
        if not self.chunks:
            return []

        # Dense: pgvector cosine via Postgres.
        router = get_router()
        vectors, _, _ = await router.embed(texts=[query])
        qvec = vectors[0]

        # Use SQLAlchemy + pgvector's distance operator. We cap at 4*top_k and re-rank with BM25.
        dense_rows = (
            (
                await session.execute(
                    select(BrandChunk, BrandChunk.embedding.cosine_distance(qvec).label("dist"))
                    .where(BrandChunk.brand_id == brand_id)
                    .order_by("dist")
                    .limit(top_k * 4)
                )
            )
            .all()
        )
        dense_scored: dict[UUID, float] = {row[0].id: 1 - float(row[1]) for row in dense_rows}

        # BM25 over all chunks.
        if self._bm25 is not None:
            scores = self._bm25.get_scores(_tokenize(query))
            bm25_pairs = [(self.chunks[i].id, float(scores[i])) for i in range(len(self.chunks))]
            bm25_pairs.sort(key=lambda p: p[1], reverse=True)
            bm25_top = bm25_pairs[: top_k * 4]
        else:
            bm25_top = []
        bm25_scored: dict[UUID, float] = dict(bm25_top)

        # RRF merge.
        ranks_dense = {cid: i + 1 for i, cid in enumerate(dense_scored.keys())}
        ranks_bm25 = {cid: i + 1 for i, (cid, _) in enumerate(bm25_top)}

        merged: dict[UUID, RetrievedChunk] = {}
        chunk_index = {c.id: c for c in self.chunks}
        for cid in set(ranks_dense) | set(ranks_bm25):
            chunk = chunk_index.get(cid)
            if not chunk:
                continue
            rrf = 0.0
            if cid in ranks_dense:
                rrf += 1 / (rrf_k + ranks_dense[cid])
            if cid in ranks_bm25:
                rrf += 1 / (rrf_k + ranks_bm25[cid])
            merged[cid] = RetrievedChunk(
                id=chunk.id,
                text=chunk.text,
                dense_score=dense_scored.get(cid),
                bm25_score=bm25_scored.get(cid),
                rrf_score=rrf,
            )

        return sorted(merged.values(), key=lambda x: x.rrf_score, reverse=True)[:top_k]
