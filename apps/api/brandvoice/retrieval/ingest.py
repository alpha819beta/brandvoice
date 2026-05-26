"""Brand corpus ingestion: chunk, embed, persist, build voice profile."""

from __future__ import annotations

from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.db.models import (
    Brand,
    BrandChunk,
    BrandDocument,
    BrandVoiceProfile,
)
from brandvoice.providers import get_router
from brandvoice.retrieval.chunker import chunk_text, count_tokens
from brandvoice.retrieval.style import aggregate_features, style_features


async def ingest_documents(
    session: AsyncSession,
    *,
    brand: Brand,
    documents: list[dict],
) -> dict:
    """Append new documents to a brand and recompute the voice profile across
    the *entire* corpus (existing + new), not just the new ones.

    documents: list of {raw_text, source_url?, title?, kind?}.
    """
    router = get_router()

    # 1. Insert new documents and chunk them.
    pending_chunk_objs: list[BrandChunk] = []
    pending_texts: list[str] = []
    new_doc_count = 0

    for doc_payload in documents:
        text = doc_payload["raw_text"].strip()
        if not text:
            continue
        doc = BrandDocument(
            brand_id=brand.id,
            source_url=doc_payload.get("source_url"),
            title=doc_payload.get("title"),
            raw_text=text,
            kind=doc_payload.get("kind", "text"),
        )
        session.add(doc)
        await session.flush()
        new_doc_count += 1

        for idx, chunk in enumerate(chunk_text(text)):
            obj = BrandChunk(
                brand_id=brand.id,
                document_id=doc.id,
                chunk_idx=idx,
                text=chunk,
                embedding=[0.0] * 1536,  # placeholder; filled below
                token_count=count_tokens(chunk),
            )
            pending_chunk_objs.append(obj)
            pending_texts.append(chunk)

    # 2. Embed new chunks in batches.
    BATCH = 96
    vectors: list[list[float]] = []
    for start in range(0, len(pending_texts), BATCH):
        batch = pending_texts[start : start + BATCH]
        vecs, _, _ = await router.embed(texts=batch)
        vectors.extend(vecs)

    for obj, vec in zip(pending_chunk_objs, vectors, strict=True):
        obj.embedding = vec
        session.add(obj)

    await session.flush()

    # 3. Recompute voice profile over the full corpus (existing + new).
    all_chunks = (
        (await session.execute(select(BrandChunk).where(BrandChunk.brand_id == brand.id)))
        .scalars()
        .all()
    )
    all_docs = (
        (
            await session.execute(
                select(BrandDocument).where(BrandDocument.brand_id == brand.id)
            )
        )
        .scalars()
        .all()
    )

    if all_chunks:
        arr = np.array([c.embedding for c in all_chunks], dtype=np.float32)
        centroid = arr.mean(axis=0).tolist()
        features = aggregate_features([style_features(d.raw_text) for d in all_docs])

        existing = (
            await session.execute(
                select(BrandVoiceProfile).where(BrandVoiceProfile.brand_id == brand.id)
            )
        ).scalar_one_or_none()
        if existing:
            existing.centroid = centroid
            existing.style_features = features
        else:
            session.add(
                BrandVoiceProfile(
                    brand_id=brand.id, centroid=centroid, style_features=features
                )
            )

    await session.flush()
    return {
        "brand_id": str(brand.id),
        "documents_added": new_doc_count,
        "chunks_added": len(pending_chunk_objs),
        "total_documents": len(all_docs),
        "total_chunks": len(all_chunks),
    }
