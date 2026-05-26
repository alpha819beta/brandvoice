"""Eval harness.

Each fixture is a YAML file with one of two modes:

  scoring:  score a pre-written draft against AI-tells + brand-voice scorers.
  e2e:      run the full agent end-to-end and check final-draft thresholds.

Reports go to apps/api/evals/reports/{timestamp}.md and to the eval_runs table.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brandvoice.agent.prompts import PROMPT_VERSION
from brandvoice.agent.runner import start_run
from brandvoice.config import get_settings
from brandvoice.db.models import Brand, Draft, EvalRun, Run
from brandvoice.db.session import SessionLocal
from brandvoice.providers.types import CallContext
from brandvoice.retrieval.ingest import ingest_documents
from brandvoice.scoring.ai_tells import score_ai_tells
from brandvoice.scoring.brand_voice import score_brand_voice

log = logging.getLogger("brandvoice.eval")

EVALS_DIR = Path(__file__).resolve().parent.parent.parent / "evals"
FIXTURES_DIR = EVALS_DIR / "fixtures"
REPORTS_DIR = EVALS_DIR / "reports"


async def _ensure_brand(session: AsyncSession, *, name: str, corpus_dir: Path) -> Brand:
    brand = (
        await session.execute(select(Brand).where(Brand.name == name))
    ).scalar_one_or_none()
    if brand is not None:
        return brand
    brand = Brand(name=name)
    session.add(brand)
    await session.flush()

    docs = []
    if corpus_dir.exists():
        for f in sorted(corpus_dir.glob("*.txt")):
            docs.append({"raw_text": f.read_text(encoding="utf-8"), "title": f.stem})
        for f in sorted(corpus_dir.glob("*.md")):
            docs.append({"raw_text": f.read_text(encoding="utf-8"), "title": f.stem})
    if docs:
        await ingest_documents(session, brand=brand, documents=docs)
    await session.commit()
    return brand


async def _eval_scoring(fixture: dict, session: AsyncSession) -> dict:
    name = fixture.get("brand_name", "eval_brand")
    corpus = Path(fixture.get("brand_corpus", ""))
    brand = await _ensure_brand(session, name=name, corpus_dir=corpus)

    draft_text = fixture["draft"]
    ctx = CallContext(role="eval")  # no run_id; calls won't be persisted
    ai_score, ai_findings = await score_ai_tells(
        draft_text, session=session, context=ctx
    )
    bv_score, bv_findings = await score_brand_voice(
        draft_text,
        brand_id=brand.id,
        retrieved_passages=[],
        session=session,
        context=ctx,
    )

    thresholds = fixture.get("thresholds", {})
    pass_ai = ai_score >= thresholds.get("ai_tells_score", 0)
    pass_bv = bv_score >= thresholds.get("brand_voice_score", 0)

    return {
        "id": fixture["id"],
        "mode": "scoring",
        "channel": fixture.get("draft_channel", "linkedin"),
        "ai_tells_score": ai_score,
        "brand_voice_score": bv_score,
        "thresholds": thresholds,
        "passed": bool(pass_ai and pass_bv),
        "ai_pass": bool(pass_ai),
        "bv_pass": bool(pass_bv),
        "ai_flags": [f.get("severity", "?") for f in ai_findings.get("flags", [])],
    }


async def _eval_e2e(fixture: dict) -> dict:
    async with SessionLocal() as session:
        name = fixture.get("brand_name", "eval_brand")
        corpus = Path(fixture.get("brand_corpus", ""))
        brand = await _ensure_brand(session, name=name, corpus_dir=corpus)

    run_id = await start_run(brand_id=brand.id, brief_text=fixture["brief"])

    # Poll for completion (simple, OK for harness).
    for _ in range(120):
        await asyncio.sleep(2)
        async with SessionLocal() as session:
            run = (
                await session.execute(select(Run).where(Run.id == run_id))
            ).scalar_one_or_none()
            if run is not None and run.status in ("completed", "failed"):
                break

    async with SessionLocal() as session:
        drafts = (
            (
                await session.execute(
                    select(Draft).where(Draft.run_id == run_id, Draft.is_final.is_(True))
                )
            )
            .scalars()
            .all()
        )
    thresholds = fixture.get("thresholds", {})
    by_channel = {d.channel: d for d in drafts}
    rows = []
    all_pass = True
    for channel, d in by_channel.items():
        pass_ai = (d.ai_tells_score or 0) >= thresholds.get("ai_tells_score", 0)
        pass_bv = (d.brand_voice_score or 0) >= thresholds.get("brand_voice_score", 0)
        all_pass = all_pass and pass_ai and pass_bv
        rows.append(
            {
                "channel": channel,
                "ai_tells_score": d.ai_tells_score,
                "brand_voice_score": d.brand_voice_score,
                "ai_pass": pass_ai,
                "bv_pass": pass_bv,
            }
        )
    return {
        "id": fixture["id"],
        "mode": "e2e",
        "run_id": str(run_id),
        "channels": rows,
        "thresholds": thresholds,
        "passed": all_pass,
    }


def _render_md(results: list[dict], summary: dict) -> str:
    lines = [
        f"# Eval report — {summary['ran_at']}",
        "",
        f"- **Prompt version:** {summary['prompt_version']}",
        f"- **Total fixtures:** {summary['total']}  ",
        f"- **Passed:** {summary['passed']} / {summary['total']}",
        f"- **Total cost:** ${summary['total_cost_usd']:.4f}" if "total_cost_usd" in summary else "",
        "",
        "| Fixture | Mode | AI-tells | Brand-voice | Status |",
        "|---|---|---:|---:|:---:|",
    ]
    for r in results:
        if r["mode"] == "scoring":
            ai = f"{r['ai_tells_score']:.2f}"
            bv = f"{r['brand_voice_score']:.2f}"
            status = "PASS" if r["passed"] else "FAIL"
            lines.append(f"| {r['id']} | scoring | {ai} | {bv} | {status} |")
        else:
            for ch in r["channels"]:
                ai = f"{ch['ai_tells_score']:.2f}" if ch["ai_tells_score"] is not None else "—"
                bv = f"{ch['brand_voice_score']:.2f}" if ch["brand_voice_score"] is not None else "—"
                status = "PASS" if ch["ai_pass"] and ch["bv_pass"] else "FAIL"
                lines.append(f"| {r['id']} ({ch['channel']}) | e2e | {ai} | {bv} | {status} |")
    lines += ["", "## Thresholds", "```json", json.dumps(_thresholds(results), indent=2), "```"]
    return "\n".join(line for line in lines if line is not None)


def _thresholds(results: list[dict]) -> dict:
    if not results:
        return {}
    return results[0].get("thresholds", {})


def load_fixtures() -> list[dict]:
    if not FIXTURES_DIR.exists():
        return []
    fixtures: list[dict] = []
    for f in sorted(FIXTURES_DIR.glob("*.yaml")):
        fixtures.append(yaml.safe_load(f.read_text(encoding="utf-8")))
    return fixtures


async def run_all() -> dict[str, Any]:
    fixtures = load_fixtures()
    if not fixtures:
        log.warning("no fixtures found in %s", FIXTURES_DIR)
        return {}

    results: list[dict] = []
    for f in fixtures:
        log.info("[eval] %s mode=%s", f["id"], f.get("mode", "scoring"))
        if f.get("mode") == "e2e":
            results.append(await _eval_e2e(f))
        else:
            async with SessionLocal() as session:
                results.append(await _eval_scoring(f, session))

    settings = get_settings()
    ran_at = datetime.now(timezone.utc)
    passed = sum(1 for r in results if r["passed"])
    summary = {
        "ran_at": ran_at.isoformat(),
        "prompt_version": PROMPT_VERSION,
        "total": len(results),
        "passed": passed,
        "ai_tells_threshold": settings.ai_tells_threshold,
        "brand_voice_threshold": settings.brand_voice_threshold,
    }
    report_md = _render_md(results, summary)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{ran_at.strftime('%Y%m%dT%H%M%S')}.md"
    path.write_text(report_md, encoding="utf-8")

    async with SessionLocal() as session:
        session.add(
            EvalRun(
                prompt_version=PROMPT_VERSION,
                results_md=report_md,
                summary=summary,
            )
        )
        await session.commit()

    log.info("[eval] wrote %s  passed=%s/%s", path, passed, len(results))
    return summary
