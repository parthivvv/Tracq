# Tracq — QA Platform for AI Agents

## Product Name: Tracq (formerly log.run)

Tracq is a QA platform that makes AI agents reliable. It captures production traces, builds a knowledge graph of agent behavior, auto-generates regression tests from failures, runs chaos simulations with real LLM calls, and (coming) blocks PRs that regress.

## Architecture

```
apps/
  api/          → FastAPI backend (trace ingestion, simulation engine, contracts, tests)
  web/          → Next.js 16 frontend (Inter font, light theme, Tavus-inspired design)
  worker/       → Celery workers (background simulation execution)
packages/
  sdk-python/   → Python SDK: AsyncLogRun, OTel exporter, auto-instrumentation
  contracts/    → Agent Contract schema (agent.yaml spec)
scripts/        → seed.sh, demo_sdk.py, test_with_metaforms.py, deploy.sh
```

## Tech Stack

**Backend:**
- Python 3.12+, FastAPI, Pydantic v2
- Celery + Redis (task queue)
- ClickHouse (traces, tool_calls, llm_calls — OLAP)
- PostgreSQL 16 (users, orgs, contracts, test suites — relational)
- FalkorDB + Graphiti (World Model — temporal knowledge graph)
- Anthropic SDK + Gemini SDK (real LLM calls in simulation)

**Frontend:**
- Next.js 16, App Router, Shadcn/ui, Tailwind CSS v4
- Inter font (not Geist), light theme default
- Clean, spacious, Tavus-inspired professional design
- Sidebar with section groupings (Observe, Test)

**SDK:**
- `AsyncLogRun` — async-native, retry with backoff, kwargs capture
- `LogRunSpanExporter` — OTel GenAI spans → Tracq trace format
- `tracq.init()` — auto-detects LangChain/OpenAI/Anthropic/CrewAI via OpenInference

## Build & Run

```bash
docker compose up -d                    # Postgres, ClickHouse, Redis, FalkorDB, MinIO
cd apps/api && set -a && source ../../.env && set +a && PYTHONPATH=. uv run uvicorn app.main:app --reload --port 8000
cd apps/web && pnpm dev                 # Port 3000
cd apps/worker && PYTHONPATH=. uv run celery -A app.celery worker -l info
```

## Coding Rules

### Python — Non-negotiable
- `uv` for packages. `ruff check` + `ruff format` before every commit.
- ALL imports at top of file. No inline imports. No exceptions.
- Pydantic v2 for all request/response schemas.
- Repository pattern for all DB access. Service layer for business logic. Routes are thin.
- Parameterized queries for ClickHouse. Never f-string interpolation.
- Async everywhere in the API. Sync-only in Celery workers.
- No mocks in tests. Real databases.
- No fake/placeholder code. If it says "simulation" it must actually call the LLM.

### TypeScript
- Strict mode. No `any`. Server Components by default. "use client" only when needed.
- Shadcn components in `src/components/ui/`. Custom components in `src/components/`.

### Design
- Light theme default. Inter font. Clean, spacious, professional.
- No colored primary buttons — use near-black. No flashy accents.
- Sidebar: section groupings, 240px wide, outline icons at strokeWidth 1.6
- Content area: px-8, py-6. Cards with subtle borders, rounded-xl.
- Status badges: tinted backgrounds, no borders. Neutral palette.

## What NOT To Do
- Do NOT write fake/mock code disguised as real features.
- Do NOT hardcode fault types or thresholds. Use ClickHouse production data.
- Do NOT re-implement what open source does better (Graphiti, OpenInference).
- Do NOT use dark theme or blue/purple color schemes.
- Do NOT use Geist font. Use Inter.
- Do NOT reference "log.run" anywhere. The product is Tracq.
- Do NOT add features without production hardening (rate limits, retries, error handling).
- Do NOT build quick demos. Build production-grade code that customers pay for.
- Do NOT ask permission. Research the best approach, decide, execute.

## Current State — Honest Assessment (Updated April 2026)

See ARCHITECTURE.md for the full production architecture plan.

### Actually Strong
- Trace capture & ClickHouse storage (right primitives, right schema, rich context)
- ClickHouse/Postgres split (correct architecture)
- Fault taxonomy from production data (deterministic, no LLM hallucination)
- Auto-compile dedup logic (two-level, order-preserving)
- TracqAgent base (prompt caching, compaction, cost ceilings, tool restrictions)
- SDK async client (contextvars-safe for concurrent use, hooks, retry)
- Frontend IA (20 pages, right product surfaces)
- Pricing module (cache-aware, per-model)

### Needs Deep Work (NOT just bug fixes — architectural changes)
- **Verdict path**: Contract validation wired in but `critical` severity doesn't fail. Baselines computed per-case not per-run. Output comparison is Jaccard word overlap (not real semantic). `status` and `max_steps` assertions not evaluated. Fault recovery = "anything happened after" not "actually recovered."
- **Replay fidelity**: Single-turn context (one user message). Hardcodes Anthropic Sonnet. Captured LLM messages not consumed. Multi-turn agents can't be faithfully replayed.
- **Auth/authz**: Password optional. RBAC not enforced. API key scopes dead. SSRF partial.
- **Durability**: All background work is fire-and-forget asyncio tasks. Celery worker only has health ping. SSE in-memory. Agent runs in process dict.
- **Contract inference**: All tools default to "read" permission. Diff doesn't cover prompt/schema/memory changes.

### Not Built Yet
- GitHub App / PR Gate (ship after verdict + auth + durability are solid)
- Embedding-based output similarity (replaces Jaccard)
- Multi-turn replay reconstruction
- Provider-aware replay (captured/pinned/default modes)
- End-to-end test suite for top product loops
- Celery tasks for suite runs, auto-compile, autonomous agents

@COMPETITIVE_ANALYSIS.md
