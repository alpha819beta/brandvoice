"""Brand corpus endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.db.models import Brand, BrandChunk, BrandDocument, BrandVoiceProfile
from brandvoice.db.session import get_session
from brandvoice.retrieval.ingest import ingest_documents

router = APIRouter(prefix="/brands", tags=["brands"])


class DocumentInput(BaseModel):
    raw_text: str = Field(min_length=20)
    source_url: str | None = None
    title: str | None = None
    kind: str = "text"


class CreateBrandRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    documents: list[DocumentInput] = Field(min_length=1, max_length=200)


class BrandSummary(BaseModel):
    id: UUID
    name: str
    document_count: int
    chunk_count: int
    has_voice_profile: bool


async def _summarize(session: AsyncSession, brand: Brand) -> BrandSummary:
    doc_count = (
        await session.execute(
            select(func.count()).select_from(BrandDocument).where(BrandDocument.brand_id == brand.id)
        )
    ).scalar_one()
    chunk_count = (
        await session.execute(
            select(func.count()).select_from(BrandChunk).where(BrandChunk.brand_id == brand.id)
        )
    ).scalar_one()
    has_voice = (
        await session.execute(
            select(func.count()).select_from(BrandVoiceProfile).where(BrandVoiceProfile.brand_id == brand.id)
        )
    ).scalar_one() > 0
    return BrandSummary(
        id=brand.id,
        name=brand.name,
        document_count=doc_count,
        chunk_count=chunk_count,
        has_voice_profile=has_voice,
    )


@router.get("", response_model=list[BrandSummary])
async def list_brands(session: AsyncSession = Depends(get_session)) -> list[BrandSummary]:
    rows = (await session.execute(select(Brand).order_by(Brand.name))).scalars().all()
    return [await _summarize(session, b) for b in rows]


@router.post("", response_model=BrandSummary, status_code=201)
async def create_brand(
    payload: CreateBrandRequest, session: AsyncSession = Depends(get_session)
) -> BrandSummary:
    existing = (
        await session.execute(select(Brand).where(Brand.name == payload.name))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, f"Brand '{payload.name}' already exists.")

    brand = Brand(name=payload.name)
    session.add(brand)
    await session.flush()

    await ingest_documents(
        session, brand=brand, documents=[d.model_dump() for d in payload.documents]
    )
    await session.commit()
    await session.refresh(brand)
    return await _summarize(session, brand)


@router.get("/{brand_id}", response_model=BrandSummary)
async def get_brand(
    brand_id: UUID, session: AsyncSession = Depends(get_session)
) -> BrandSummary:
    brand = (
        await session.execute(select(Brand).where(Brand.id == brand_id))
    ).scalar_one_or_none()
    if brand is None:
        raise HTTPException(404, "brand not found")
    return await _summarize(session, brand)


@router.post("/{brand_id}/documents", response_model=BrandSummary)
async def add_documents(
    brand_id: UUID,
    payload: list[DocumentInput],
    session: AsyncSession = Depends(get_session),
) -> BrandSummary:
    brand = (
        await session.execute(select(Brand).where(Brand.id == brand_id))
    ).scalar_one_or_none()
    if brand is None:
        raise HTTPException(404, "brand not found")
    await ingest_documents(
        session, brand=brand, documents=[d.model_dump() for d in payload]
    )
    await session.commit()
    return await _summarize(session, brand)
