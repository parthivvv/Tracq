# Tracq

**QA platform for AI agents.**

Tracq captures production traces from any agent framework, builds a knowledge graph of agent behavior, auto-generates chaos-tested regression suites, and runs simulations with real LLM calls.

## Quick Start

```bash
pip install tracq
```

```python
import tracq
tracq.init()

# Works with LangChain, OpenAI, Anthropic, CrewAI
# Traces flow automatically. No manual instrumentation.
```

## What It Does

1. **Trace capture** — auto-instruments your agent via OpenTelemetry. Captures system prompts, tool calls, LLM responses, costs, latencies.
2. **World Model** — temporal knowledge graph (Graphiti + FalkorDB) that learns your agent's behavior patterns and failure modes over time.
3. **Auto-regression tests** — every production failure automatically becomes a test case. Deduplicated. No manual work.
4. **Chaos simulation** — runs your agent with real LLM calls against faulted tool responses. 12 semantic fault types derived from production data.
5. **Agent contracts** — auto-inferred from traces. Tools, budgets, SLOs, routing constraints. Versioned and diffable.

## Local Development

```bash
docker compose up -d              # Postgres, ClickHouse, Redis, FalkorDB, MinIO

cd apps/api && PYTHONPATH=. uv run uvicorn app.main:app --reload --port 8000
cd apps/web && pnpm dev           # Port 3000
cd apps/worker && PYTHONPATH=. uv run celery -A app.celery worker -l info
```

## Architecture

```
apps/api/       → FastAPI backend
apps/web/       → Next.js frontend
apps/worker/    → Celery background workers
packages/
  sdk-python/   → Python SDK (AsyncLogRun, OTel exporter, auto-instrumentation)
  contracts/    → Agent Contract schema
```

**Databases:** ClickHouse (traces), PostgreSQL (metadata), FalkorDB (knowledge graph)

## Deploy

```bash
cp .env.production.example .env.production
bash scripts/deploy.sh
```

## License

Proprietary.
