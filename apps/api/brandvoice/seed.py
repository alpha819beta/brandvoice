"""Seed the demo Creatr brand from `corpora/creatr/`.

CLI:  python -m brandvoice.seed
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from sqlalchemy import select

from brandvoice.db.models import Brand
from brandvoice.db.session import SessionLocal
from brandvoice.retrieval.ingest import ingest_documents

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("brandvoice.seed")

CORPUS_DIR = Path(__file__).resolve().parents[3] / "corpora" / "creatr"


async def seed_creatr(*, brand_name: str = "creatr", reset: bool = False) -> None:
    if not CORPUS_DIR.exists():
        log.error("corpus dir missing: %s", CORPUS_DIR)
        return

    docs = []
    for f in sorted(CORPUS_DIR.glob("*.md")):
        docs.append(
            {"raw_text": f.read_text(encoding="utf-8"), "title": f.stem, "kind": "markdown"}
        )
    for f in sorted(CORPUS_DIR.glob("*.txt")):
        docs.append({"raw_text": f.read_text(encoding="utf-8"), "title": f.stem})

    if not docs:
        log.error("no documents found in %s", CORPUS_DIR)
        return

    async with SessionLocal() as session:
        existing = (
            await session.execute(select(Brand).where(Brand.name == brand_name))
        ).scalar_one_or_none()
        if existing is not None:
            if not reset:
                log.info("brand '%s' already exists; skipping (use reset=True)", brand_name)
                return
            await session.delete(existing)
            await session.flush()

        brand = Brand(name=brand_name)
        session.add(brand)
        await session.flush()

        result = await ingest_documents(session, brand=brand, documents=docs)
        await session.commit()
        log.info("seeded %s: %s", brand_name, result)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="creatr")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    asyncio.run(seed_creatr(brand_name=args.name, reset=args.reset))


if __name__ == "__main__":
    main()
