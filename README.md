# Tracq

**QA platform for AI agents.** Capture production traces, auto-generate chaos-tested regression suites, enforce agent contracts at the PR gate.

Tracq turns every production failure into a replayable test with fault injection, so the next version of your agent can't regress.

---

## Table of Contents

- [Quick Start](#quick-start)
- [What Tracq Does](#what-tracq-does)
- [Prerequisites](#prerequisites)
- [Local Development](#local-development)
- [SDK](#sdk)
- [API](#api)
- [Architecture](#architecture)
- [Testing](#testing)
- [Production Deployment](#production-deployment)
- [Scripts](#scripts)
- [License](#license)

---

## Quick Start

```bash
# 1. Start infrastructure
docker compose up -d

# 2. Start API
cd apps/api && PYTHONPATH=. uv run uvicorn app.main:app --reload --port 8000

# 3. Start frontend
cd apps/web && pnpm install && pnpm dev

# 4. Seed demo data
bash scripts/seed.sh
```

Open [localhost:3000](http://localhost:3000) and log in with `demo@tracq.dev` / `tracq_demo_2026!`.

---

## What Tracq Does

1. **Trace capture** — Auto-instruments your agent via OpenTelemetry. Captures system prompts, tool calls, LLM responses, costs, and latencies across any framework.
2. **World Model** — Temporal knowledge graph (Graphiti + FalkorDB) that learns your agent's behavior patterns and failure modes over time.
3. **Auto-regression tests** — Every production failure automatically becomes a deduplicated, replayable test case. No manual curation.
4. **Chaos simulation** — Replays your agent with real LLM calls against faulted tool responses: 429s, timeouts, schema drift, partial objects, rate limits.
5. **Agent contracts** — Auto-inferred from traces. Declares tools, permissions, budgets, SLOs, and routing constraints. Versioned, diffable, enforceable.
6. **PR gate** — Blocks merges when agent behavior regresses. Explainable diffs show exactly what changed: tools added, permissions widened, cost-per-success increased.

---

## Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Docker | 24+ | [docker.com](https://docs.docker.com/get-docker/) |
| Python | 3.12+ | [python.org](https://www.python.org/) |
| uv | latest | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js | 20+ | [nodejs.org](https://nodejs.org/) |
| pnpm | 9+ | `npm install -g pnpm` |

---

## Local Development

### 1. Start infrastructure

```bash
docker compose up -d
```

This starts:

| Service | Port | Purpose |
|---------|------|---------|
| PostgreSQL | 5432 | Metadata (users, orgs, contracts, test suites) |
| ClickHouse | 8123 | Trace analytics (traces, tool_calls, llm_calls) |
| Redis | 6379 | Cache and sessions |
| FalkorDB | 6380 | Knowledge graph (World Model) |
| MinIO | 9090 (API), 9091 (console) | S3-compatible artifact storage |
| Temporal | 7233 | Workflow orchestration |
| Temporal UI | 8080 | Workflow dashboard |

Default credentials for all dev services: `tracq` / `tracq_dev`.

### 2. Start the API

```bash
cd apps/api
set -a && source ../../.env && set +a
PYTHONPATH=. uv run uvicorn app.main:app --reload --port 8000
```

API docs at [localhost:8000/api/docs](http://localhost:8000/api/docs).

### 3. Start the frontend

```bash
cd apps/web
pnpm install
pnpm dev
```

Frontend at [localhost:3000](http://localhost:3000).

### 4. Start the worker (optional)

```bash
cd apps/worker
PYTHONPATH=. uv run python -m tracq_worker.worker
```

Required for background test suite execution and change intelligence workflows.

### 5. Seed demo data (optional)

```bash
bash scripts/seed.sh
```

Creates a demo account, 2 agents, 12 traces (including failures), inferred contracts, and compiled regression tests. Login: `demo@tracq.dev` / `tracq_demo_2026!`.

### Environment Variables

Copy the example and fill in values:

```bash
cp .env.production.example .env
```

Key variables:

| Variable | Default (dev) | Description |
|----------|---------------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://tracq:tracq_dev@localhost:5432/tracq` | PostgreSQL async connection |
| `CLICKHOUSE_URL` | `http://tracq:tracq_dev@localhost:8123/tracq` | ClickHouse HTTP endpoint |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection |
| `S3_ENDPOINT` | `http://localhost:9090` | MinIO/S3 endpoint |
| `JWT_SECRET` | (generate) | `openssl rand -hex 32` |
| `TEMPORAL_ADDRESS` | `localhost:7233` | Temporal server |

Feature flags (all off by default): `FF_TEMPORAL_WORKFLOW`, `FF_GITHUB_APP`, `FF_CHANGE_INTELLIGENCE`, `FF_ENFORCEMENT`.

See `apps/api/app/config.py` for the full list.

---

## SDK

### Install

```bash
pip install tracq                    # Core
pip install "tracq[openai]"         # + OpenAI auto-instrumentation
pip install "tracq[anthropic]"      # + Anthropic auto-instrumentation
pip install "tracq[langchain]"      # + LangChain/LangGraph
pip install "tracq[all]"            # Everything
```

### Zero-code instrumentation

```python
import tracq
tracq.init()

# That's it. Traces flow automatically for:
# OpenAI, Anthropic, LangChain, LangGraph, CrewAI, LlamaIndex
```

Set `TRACQ_API_KEY` and `TRACQ_BASE_URL` (defaults to `http://localhost:8000`).

### Manual instrumentation

**Async (recommended):**

```python
from tracq import AsyncLogRun

lr = AsyncLogRun(api_key="tr_xxx")

@lr.trace("support-agent")
async def handle_request(user_input):
    result = await search_kb(user_input)
    lr.tool_call("search_kb", input={"q": user_input}, output=result)
    lr.llm_call("claude-sonnet-4", provider="anthropic",
                prompt_tokens=500, completion_tokens=100, cost_usd=0.01)
    return "Response"
```

**Sync:**

```python
from tracq import LogRun

lr = LogRun(api_key="tr_xxx")

@lr.trace("research-agent")
def handle_request(user_input):
    lr.tool_call("search", input={"q": user_input}, output={"results": 5})
    lr.llm_call("gpt-4o", provider="openai",
                prompt_tokens=500, completion_tokens=100)
    return "Response"
```

**Context manager:**

```python
with lr.start_trace("my-agent", name="custom-trace") as trace:
    trace.full_input = "User input"
    lr.tool_call("search", input={"q": "test"})
    trace.full_output = "Output"
```

**Events and constraints:**

```python
lr.event("payment_validated", {"amount": 99.99, "currency": "USD"})
lr.constraint("max_refund_amount", 500.0, "Maximum refund without manager approval")
```

---

## API

Base path: `/api/v1`. Interactive docs at `/api/docs`.

### Key endpoints

**Auth:**
- `POST /auth/signup` — Create account (email, name, org_name, password)
- `POST /auth/login` — Login, returns JWT
- `POST /auth/api-keys` — Create API key with scopes (`trace:write`, `trace:read`, `test:read`, `contract:read`)

**Traces:**
- `POST /traces/` — Ingest a single trace
- `POST /traces/bulk` — Bulk ingest
- `GET /traces/` — List traces with pagination

**Contracts:**
- `POST /contracts/infer/{agent_id}` — Auto-infer contract from production traces

**Tests:**
- `POST /tests/compile/{agent_id}/{trace_id}` — Compile regression test from a trace
- `POST /tests/suites/{suite_id}/run` — Execute test suite
- `GET /tests/runs/{run_id}` — Poll run results

**Simulation:**
- `POST /simulation/` — Run chaos simulation with real LLM calls

**Other:** Agents, World Model, Fault Taxonomy, Conversations, Gate Decisions, Change Sets, Issues, Proactive Scenarios, Dashboard.

---

## Architecture

```
apps/
  api/          -> FastAPI backend (Python 3.12, Pydantic v2)
  web/          -> Next.js 16, React 19, Tailwind 4, shadcn/ui
  worker/       -> Temporal workers (suite runs, change intelligence)
packages/
  sdk-python/   -> Python SDK (async/sync clients, OTel exporter, auto-instrumentation)
  contracts/    -> Agent Contract schema (agent.yaml spec)
scripts/        -> seed.sh, deploy.sh, demo_sdk.py
```

**Data stores:**
- **ClickHouse** — Traces, tool calls, LLM calls (OLAP, columnar, fast aggregation)
- **PostgreSQL 16** — Users, orgs, contracts, test suites, gate decisions (relational, ACID)
- **FalkorDB + Graphiti** — World Model (temporal knowledge graph of agent behavior)
- **Redis** — Cache, sessions, rate limiting
- **MinIO** — Replay artifacts, evidence bundles (S3-compatible)

**Orchestration:** Temporal for durable workflow execution (test suite runs, change intelligence pipelines).

---

## Testing

```bash
# Run all API tests
cd apps/api && uv run pytest

# Run a specific test
uv run pytest tests/test_auth_rbac.py

# Run worker tests
cd apps/worker && uv run pytest

# Run contract schema tests
cd packages/contracts && uv run pytest

# Run SDK tests
cd packages/sdk-python && uv run pytest
```

Tests use real databases (no mocks). Make sure `docker compose up -d` is running.

---

## Production Deployment

### 1. Configure secrets

```bash
cp .env.production.example .env.production
```

Generate all passwords:

```bash
openssl rand -hex 32  # Use for POSTGRES_PASSWORD, CLICKHOUSE_PASSWORD, REDIS_PASSWORD, JWT_SECRET
```

Set your `DOMAIN` (e.g., `tracq.dev`).

### 2. Deploy

```bash
bash scripts/deploy.sh
```

This builds and starts all services via `docker-compose.prod.yml` with Caddy as the reverse proxy (automatic HTTPS via Let's Encrypt).

### Production services

Everything from the dev stack, plus:
- **API** container (FastAPI + Uvicorn)
- **Web** container (Next.js standalone build)
- **Worker** container (Temporal workers)
- **Caddy** reverse proxy (ports 80/443, automatic TLS)

---

## Scripts

| Script | Usage | What it does |
|--------|-------|-------------|
| `scripts/seed.sh` | `bash scripts/seed.sh` | Seeds demo account, agents, traces, contracts, and tests |
| `scripts/deploy.sh` | `bash scripts/deploy.sh` | Production deployment with Docker Compose + Caddy |
| `scripts/demo_sdk.py` | `API_KEY=tr_xxx python scripts/demo_sdk.py` | Demonstrates SDK decorator, context manager, and error capture |
| `scripts/test_with_metaforms.py` | `API_KEY=tr_xxx python scripts/test_with_metaforms.py` | Sends realistic multi-agent traces (5 agents, tool calls, failures) |

---

## License

Proprietary.
