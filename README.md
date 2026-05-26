# BrandVoice

> Agentic, multi-channel content engine with a hard *"doesn't sound AI-generated"* bar, multi-provider routing, full audit trail, and regression evals.

## What it does

Drop ~10 samples of a brand's existing content + a topic brief, get back a LinkedIn post and a short-form Reel script — every output passes a brand-voice retrieval check + an "AI-tells" detector, with full audit trail and a regression eval suite.

## Architecture

```
Next.js 15 (App Router, shadcn/ui)
        ▼  REST + SSE
FastAPI (async)
  ├── Provider router (Anthropic | OpenAI, retries, fallback, cost/latency logging)
  ├── LangGraph agent: brief → retrieve → plan → write → score → rewrite → finalize
  ├── Hybrid retrieval (BM25 + pgvector + optional Cohere rerank)
  ├── AI-tells detector (rules + LLM-as-judge)
  └── Brand-voice scorer (centroid cosine + style features + LLM-judge)
        ▼
Postgres + pgvector (corpora, runs, drafts, llm_calls, evals)
```

## Local dev

### Prereqs

- Python 3.10+
- Node 20+
- Docker Desktop (for Postgres+pgvector)
- An `OPENAI_API_KEY` (required) and ideally `ANTHROPIC_API_KEY` (auto-promoted to primary when present)

### Setup

```bash
cp .env.example .env       # fill in OPENAI_API_KEY at minimum

# 1. Start Postgres + pgvector
npm run db:up

# 2. Backend
cd apps/api
python -m venv .venv
.venv\Scripts\activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
uvicorn brandvoice.main:app --reload

# 3. Frontend (new terminal)
cd apps/web
npm install
npm run dev
```

Open http://localhost:3000.

### Run an eval pass

```bash
cd apps/api
python -m brandvoice.eval
```

Writes `apps/api/evals/reports/{timestamp}.md`.

## Production deploy

- **Backend + DB:** Railway (Postgres add-on with `pgvector`)
- **Frontend:** Vercel (set `NEXT_PUBLIC_API_URL` to the Railway service URL)

## Repo layout

```
apps/
  api/          FastAPI + LangGraph agent + Postgres
  web/          Next.js 15 app
corpora/        Pre-seeded brand corpora for demo
scripts/        DB init + utility scripts
docker-compose.yml
```
