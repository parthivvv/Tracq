# log.run — Technical Build Plan

**Last Updated:** 2026-03-30
**Domain:** log.run
**Goal:** Production-ready MVP in 8-12 weeks

---

## Build Philosophy

### How to Build This With Claude Code

This project is designed to be built entirely with Claude Code as the primary development tool. The `.claude/` directory contains everything Claude needs to maintain context across sessions:

| File | Purpose |
|------|---------|
| `CLAUDE.md` | Master context: architecture, conventions, commands. Loaded every session. |
| `.claude/skills/api-design/` | Patterns for REST API endpoint design |
| `.claude/skills/trace-engine/` | ClickHouse schema, ingestion pipeline, query patterns |
| `.claude/skills/contract-engine/` | agent.yaml spec, inference, diffing, enforcement |
| `.claude/skills/replay-engine/` | TraceForge, chaos engineering, deterministic/stochastic replay |
| `.claude/skills/pr-gate/` | GitHub App, Checks API, explainable diffs |
| `.claude/skills/deploy/` | Docker, K8s, environment variables, deployment |
| `.claude/skills/test/` | Testing commands and conventions |
| `.claude/agents/security-reviewer.md` | Security review subagent |
| `.claude/agents/db-architect.md` | Database review subagent |
| `.claude/agents/ui-reviewer.md` | Frontend review subagent |
| `COMPETITIVE_ANALYSIS.md` | Full competitor teardown (referenced from CLAUDE.md) |

### Session Strategy

**Rule: One feature per session. `/clear` between features.**

Each build session should:
1. Start with a clear goal ("Build trace ingestion endpoint")
2. Use Plan Mode first for anything touching >3 files
3. Implement with verification (tests, type checks)
4. Use subagents for review before committing
5. `/clear` when done

**For large features, use the Writer/Reviewer pattern:**
- Session A: Implement the feature
- Session B: Review for security, performance, edge cases
- Session A: Address review feedback

### Parallel Session Strategy

When building independent services, run multiple Claude Code sessions:
- Session 1: Backend API (apps/api)
- Session 2: Frontend (apps/web)
- Session 3: Worker (apps/worker)
- They share schemas via `packages/proto/` and `packages/contracts/`

---

## Phase 1: Foundation (Weeks 1-3)

### Sprint 1.1: Project Scaffolding (Week 1)

**Goal:** Monorepo structure, all services booting, CI green.

```
Step 1: Initialize monorepo
  - pnpm workspace (root package.json)
  - uv workspace (root pyproject.toml)
  - Git init + .gitignore
  - Install Impeccable: npx skills add pbakaus/impeccable

Step 2: Backend API scaffold
  - apps/api/ with FastAPI
  - Pydantic v2 base schemas
  - SQLAlchemy 2.0 async setup
  - Alembic config
  - Health check endpoint: GET /api/v1/health
  - Docker + docker-compose.yml (Postgres, ClickHouse, Redis)
  - uv for dependency management

Step 3: Frontend scaffold
  - apps/web/ with Next.js 15 (App Router)
  - Shadcn/ui setup + Tailwind v4
  - Base layout (sidebar, header, content area)
  - Auth pages (login, signup) — NextAuth with email magic link
  - Landing page shell

Step 4: Worker scaffold
  - apps/worker/ with Celery + Redis
  - Basic task: health check ping
  - Shared config with API

Step 5: Shared packages
  - packages/contracts/ — agent.yaml JSON Schema + Pydantic model
  - packages/proto/ — shared TypeScript + Python types
  - packages/sdk-python/ — stub
  - packages/sdk-ts/ — stub

Step 6: CI/CD
  - GitHub Actions: lint, typecheck, test on every PR
  - Docker build verification
```

**Deliverable:** `docker compose up` boots everything. CI passes. Landing page renders.

### Sprint 1.2: Auth & Multi-tenancy (Week 2)

```
Step 1: Database models
  - Users (id, email, name, avatar_url, created_at, updated_at)
  - Organizations (id, name, slug, plan, created_at, updated_at)
  - Memberships (user_id, org_id, role: owner|admin|member|viewer)
  - API Keys (id, org_id, key_hash, name, last_used_at, scopes)
  - Alembic migrations for all

Step 2: Auth flow
  - NextAuth with email magic link + GitHub OAuth
  - JWT issued on login, verified by API
  - API middleware: extract org_id from JWT, inject into request state
  - Every DB query scoped by org_id (multi-tenant isolation)

Step 3: API key auth
  - POST /api/v1/api-keys — create API key (returns key once, stores hash)
  - API middleware: accept Bearer token (JWT) OR x-api-key header
  - SDK auth uses API keys

Step 4: Organization management
  - POST /api/v1/orgs — create org
  - GET /api/v1/orgs/:id — org details
  - POST /api/v1/orgs/:id/members — invite member
  - RBAC: owner can manage members, admin can manage agents, member can view
```

### Sprint 1.3: Trace Ingestion (Week 3)

```
Step 1: ClickHouse schema
  - Create tables: traces, spans, tool_calls, llm_calls
  - Materialized views for: trace_metrics, tool_metrics
  - Versioned migration scripts in infra/clickhouse/

Step 2: Ingestion API
  - POST /api/v1/traces — single trace ingest
  - POST /api/v1/traces/bulk — batch ingest (up to 1000)
  - POST /api/v1/traces/otlp — OTel OTLP/HTTP (protobuf + JSON)
  - Validation: Pydantic schemas for all formats
  - Normalization pipeline (Celery task):
    - Extract tool calls from span attributes
    - Extract LLM calls, compute costs
    - Detect routing patterns
    - Compute trace metrics

Step 3: Python SDK (basic)
  - @logrun.trace decorator — auto-captures function calls as spans
  - logrun.tool_call() — explicit tool call recording
  - Batched async sender (flush every 5s or 100 traces)
  - Auth via API key

Step 4: Trace explorer UI
  - Dashboard page: /dashboard/traces
  - Trace list with filters (time range, status, agent)
  - Trace detail: waterfall view (spans timeline)
  - Tool call detail: input/output/latency/status
```

**Deliverable:** SDK sends traces → API ingests → ClickHouse stores → Dashboard shows.

---

## Phase 2: Core Engine (Weeks 4-7)

### Sprint 2.1: Agent Contract Engine (Week 4-5)

```
Step 1: Contract inference
  - Celery task: analyze N traces → infer agent.yaml
  - Tool discovery: names, schemas, frequency, permissions
  - Budget inference: avg/p95/max cost per trace
  - SLO inference: success rate, latency, cost distributions
  - Routing pattern detection: step counts, parallelism

Step 2: Contract storage & versioning
  - Postgres: agent_contracts table (id, org_id, agent_id, version, yaml_content, status: draft|promoted|enforced)
  - Diff engine: semantic YAML diffing (understands contract structure)
  - API: GET/POST/PUT /api/v1/contracts

Step 3: Contract UI
  - /dashboard/contracts — list all contracts
  - /dashboard/contracts/:id — contract detail with Monaco editor
  - Version history with diffs
  - "Promote to enforced" workflow
  - Compliance dashboard: % of traces that comply with contract

Step 4: Contract validation
  - Fast validator (<100ms): check trace against contract
  - Violations: tool not in contract, permission exceeded, budget exceeded, SLO miss
  - Real-time compliance scoring on trace ingestion
```

### Sprint 2.2: TraceForge — Test Generation (Week 5-6)

```
Step 1: Failure detection
  - Rules engine: flag traces as regression candidates
  - Triggers: tool errors, cost spikes, SLO violations, timeouts, anomalies
  - Manual flag: user marks trace as "add to regression suite"

Step 2: Test compilation
  - Celery task: trace → replayable test case
  - Capture: full state (input, tool schemas/responses, memory, routing)
  - Generate: test class with assertions (success rate, cost, steps, tool constraints)
  - Store: Postgres test_suites, test_cases tables

Step 3: Test suite management UI
  - /dashboard/tests — list test suites by agent
  - /dashboard/tests/:id — test cases, last run results
  - Manual test creation (pick trace, configure assertions)
  - Test run history with pass/fail trends
```

### Sprint 2.3: Replay Engine (Week 6-7)

```
Step 1: Deterministic replay executor
  - Celery task: execute test case in sandbox
  - Tool mock layer: intercept calls, return captured responses
  - Step-by-step execution with state tracking
  - Assertion evaluation
  - Result storage (Postgres + ClickHouse)

Step 2: Chaos injection
  - Chaos profile configuration
  - Fault injection during replay (429s, timeouts, schema drift, etc.)
  - Seeded randomness for reproducibility

Step 3: Stochastic replay
  - Run N replays with chaos injection
  - Compute statistical results (mean, stddev, confidence intervals)
  - Variance band assertions

Step 4: Replay UI
  - /dashboard/tests/:id/runs/:runId — replay detail
  - Step-by-step visualization (what happened at each step)
  - Diff view: expected vs actual at each step
  - Chaos injection markers (which faults were injected)
```

---

## Phase 3: Enforcement (Weeks 8-10)

### Sprint 3.1: GitHub PR Gate (Week 8-9)

```
Step 1: GitHub App
  - Register GitHub App (log.run)
  - Webhook handler: POST /api/v1/webhooks/github
  - Events: pull_request.opened, pull_request.synchronize, check_suite.requested
  - Installation flow: OAuth + app installation

Step 2: PR analysis pipeline
  - On PR event: identify affected agents
  - Run regression suite against PR branch
  - Compute contract diff
  - Compute economic impact (projected cost changes)

Step 3: Check Run posting
  - Create Check Run with "in_progress" status
  - Stream updates as tests complete
  - Final result: pass/warn/block with full details
  - Annotations on specific files

Step 4: Gate configuration
  - .logrun/gate.yaml in customer repo
  - Modes: enforce (block), warn (comment), disabled
  - Configurable thresholds
  - Finance approval workflow (pending approval state)
```

### Sprint 3.2: Economic Gates & Dashboard (Week 9-10)

```
Step 1: Cost computation engine
  - Per-trace cost (LLM costs + tool costs + compute)
  - Cost-per-success metric
  - Projected cost impact of changes
  - Historical cost trends

Step 2: Finance surface
  - /dashboard/economics — fleet economics dashboard
  - Cost breakdown: by agent, by model, by tool
  - Trend charts: cost over time, cost per success
  - Budget alerts and forecasting

Step 3: Approval workflow
  - PR gate flags high-cost changes
  - Finance team gets notification (email, Slack)
  - Approve/reject from dashboard or Slack
  - Approval status reflected in GitHub Check
```

---

## Phase 4: Polish & Launch (Weeks 10-12)

### Sprint 4.1: Import Adapters & Onboarding

```
- LangSmith trace importer
- Langfuse trace importer
- Braintrust trace importer
- Generic JSON/CSV import
- Onboarding wizard: connect → import → infer contract → first test
- Interactive product tour
```

### Sprint 4.2: Landing Page & Docs

```
- Marketing landing page (log.run)
- Documentation site (/docs)
- API reference (auto-generated from OpenAPI)
- SDK quickstart guides (Python, TypeScript)
- Blog: "Why We Built log.run"
```

### Sprint 4.3: Hardening

```
- Rate limiting on all public endpoints
- Error monitoring (Sentry)
- Performance monitoring (we dogfood our own traces)
- Load testing (k6 scripts)
- Security audit (use security-reviewer subagent)
- SOC2 compliance groundwork
```

---

## System Design Patterns

### 1. Repository Pattern (Backend)

```
routes/          → HTTP handling, input validation, response formatting
  ↓
services/        → Business logic, orchestration, authorization
  ↓
repositories/    → Database access, query building
  ↓
models/          → SQLAlchemy ORM models (Postgres) / raw queries (ClickHouse)
```

### 2. Event-Driven Processing

```
Trace Ingested
  → Event: trace.created
  → Handlers:
    - Contract compliance check (sync, fast)
    - Metrics computation (async, Celery)
    - Contract inference update (async, batched)
    - Anomaly detection (async, Celery)
    - TraceForge candidate check (async, Celery)
```

### 3. Multi-Tenant Isolation

Every query includes `org_id`. Enforced at:
- API middleware (extracts from JWT/API key)
- Repository layer (all queries filter by org_id)
- ClickHouse (partition includes org_id in sort key)
- Row-level security is defense-in-depth, not primary mechanism

### 4. Idempotent Ingestion

Traces can be re-sent safely:
- ClickHouse: ReplacingMergeTree deduplicates by trace_id
- API: 201 on first insert, 200 on duplicate (upsert semantics)
- SDK: at-least-once delivery with client-side buffering

### 5. Contract-as-Code

The agent.yaml lives in the customer's repo AND in log.run's database:
- Source of truth: Git (customer's repo)
- Synced to log.run on: PR events, manual import, periodic sync
- Inference creates drafts in log.run → exported to Git when promoted

---

## Database Schema (Key Tables)

### PostgreSQL

```sql
-- Organizations
organizations (id uuid7, name, slug unique, plan, settings jsonb, created_at, updated_at, deleted_at)

-- Users
users (id uuid7, email unique, name, avatar_url, created_at, updated_at)
memberships (user_id, org_id, role, created_at) PK(user_id, org_id)

-- API Keys
api_keys (id uuid7, org_id, key_hash, name, scopes text[], last_used_at, created_at, revoked_at)

-- Agents
agents (id uuid7, org_id, name, description, status, created_at, updated_at)

-- Contracts
agent_contracts (id uuid7, org_id, agent_id, version int, yaml_content text, parsed jsonb, status, created_at)
contract_diffs (id uuid7, contract_id, pr_number, diff_content jsonb, economic_impact jsonb, created_at)

-- Test Suites
test_suites (id uuid7, org_id, agent_id, name, config jsonb, created_at, updated_at)
test_cases (id uuid7, suite_id, source_trace_id, name, captured_state jsonb, assertions jsonb, chaos_config jsonb, created_at)
test_runs (id uuid7, suite_id, trigger, status, started_at, completed_at, results_summary jsonb)
test_results (id uuid7, run_id, case_id, status, duration_ms, assertions_results jsonb, replay_trace_id)

-- PR Gates
gate_decisions (id uuid7, org_id, pr_number, repo, decision, details jsonb, approvals jsonb, created_at)

-- GitHub
github_installations (id uuid7, org_id, installation_id bigint, account_login, repos jsonb, created_at)
```

### ClickHouse

```sql
-- Traces (ReplacingMergeTree)
traces (trace_id, org_id, agent_id, status, started_at, ended_at, duration_ms, total_cost_usd, metadata)
ORDER BY (org_id, agent_id, started_at)
PARTITION BY toYYYYMM(started_at)

-- Spans
spans (span_id, trace_id, org_id, parent_span_id, name, kind, started_at, ended_at, duration_ms, attributes, status)
ORDER BY (org_id, trace_id, started_at)

-- Tool Calls (extracted from spans)
tool_calls (id, span_id, trace_id, org_id, tool_name, input_schema, input_data, output_data, latency_ms, status_code, error, cost_usd, started_at)
ORDER BY (org_id, tool_name, started_at)

-- LLM Calls
llm_calls (id, span_id, trace_id, org_id, provider, model, prompt_tokens, completion_tokens, total_tokens, cost_usd, latency_ms, started_at)
ORDER BY (org_id, model, started_at)

-- Materialized Views
trace_metrics_hourly: AggregatingMergeTree — success_rate, avg_cost, p95_latency by agent by hour
tool_metrics_hourly: AggregatingMergeTree — error_rate, avg_latency, call_count by tool by hour
```

---

## API Endpoint Map (MVP)

### Auth
```
POST   /api/v1/auth/login          — Magic link / OAuth initiate
POST   /api/v1/auth/callback       — OAuth callback
POST   /api/v1/auth/refresh        — Refresh JWT
POST   /api/v1/api-keys            — Create API key
GET    /api/v1/api-keys            — List API keys
DELETE /api/v1/api-keys/:id        — Revoke API key
```

### Organizations
```
POST   /api/v1/orgs                — Create org
GET    /api/v1/orgs/:id            — Get org
PATCH  /api/v1/orgs/:id            — Update org
POST   /api/v1/orgs/:id/members    — Invite member
GET    /api/v1/orgs/:id/members    — List members
```

### Traces
```
POST   /api/v1/traces              — Ingest single trace
POST   /api/v1/traces/bulk         — Ingest batch
POST   /api/v1/traces/otlp         — OTel OTLP ingest
GET    /api/v1/traces              — List traces (cursor pagination)
GET    /api/v1/traces/:id          — Get trace detail (spans, tool calls)
GET    /api/v1/traces/:id/spans    — Get spans for trace
```

### Agents
```
POST   /api/v1/agents              — Create/register agent
GET    /api/v1/agents              — List agents
GET    /api/v1/agents/:id          — Get agent detail
GET    /api/v1/agents/:id/metrics  — Get agent metrics
```

### Contracts
```
GET    /api/v1/contracts           — List contracts
POST   /api/v1/contracts           — Create/import contract
GET    /api/v1/contracts/:id       — Get contract (specific version)
PUT    /api/v1/contracts/:id       — Update contract
POST   /api/v1/contracts/:id/promote — Promote draft → enforced
GET    /api/v1/contracts/:id/diff  — Get diff between versions
POST   /api/v1/contracts/infer     — Trigger contract inference from traces
```

### Test Suites
```
GET    /api/v1/test-suites              — List test suites
POST   /api/v1/test-suites              — Create test suite
GET    /api/v1/test-suites/:id          — Get test suite
POST   /api/v1/test-suites/:id/run      — Trigger test run
GET    /api/v1/test-suites/:id/runs     — List test runs
GET    /api/v1/test-runs/:id            — Get test run results
GET    /api/v1/test-runs/:id/results    — Get individual test results
```

### PR Gate
```
POST   /api/v1/webhooks/github          — GitHub webhook handler
GET    /api/v1/gates/:prId              — Get gate decision for PR
POST   /api/v1/gates/:prId/approve      — Finance approval
```

### Economics
```
GET    /api/v1/economics/overview       — Fleet economics summary
GET    /api/v1/economics/agents/:id     — Agent cost breakdown
GET    /api/v1/economics/forecast       — Cost forecast
```

---

## Frontend Page Map

```
/                           — Landing page (marketing)
/login                      — Auth (magic link + GitHub)
/signup                     — Registration
/dashboard                  — Overview (key metrics, recent activity)
/dashboard/traces           — Trace explorer (list + filters)
/dashboard/traces/:id       — Trace detail (waterfall, tool calls)
/dashboard/agents           — Agent registry
/dashboard/agents/:id       — Agent detail (metrics, contract, tests)
/dashboard/contracts        — Contract list
/dashboard/contracts/:id    — Contract editor (Monaco) + version history
/dashboard/tests            — Test suite list
/dashboard/tests/:id        — Test suite detail + runs
/dashboard/tests/runs/:id   — Test run detail (results, replays)
/dashboard/gates            — PR gate decisions log
/dashboard/gates/:id        — Gate decision detail
/dashboard/economics        — Fleet economics dashboard
/dashboard/settings         — Org settings, API keys, GitHub integration
/docs                       — Documentation
```

---

## How to Start Building

### Session 1: Scaffolding
```
Prompt: "Set up the monorepo. Create apps/api with FastAPI + SQLAlchemy + Alembic,
apps/web with Next.js 15 + Shadcn + Tailwind, apps/worker with Celery.
Add Docker Compose with Postgres, ClickHouse, Redis.
Install Impeccable design skills. Get everything booting."
```

### Session 2: Auth
```
Prompt: "Build the auth system. NextAuth with email magic link + GitHub OAuth.
JWT verification in the API. Multi-tenant isolation with org_id.
User + Org + Membership models. API key generation."
```

### Session 3: Trace Ingestion
```
Prompt: "Build the trace ingestion pipeline. ClickHouse tables for traces, spans,
tool_calls, llm_calls. POST /api/v1/traces endpoint. Normalization as Celery task.
Basic trace explorer UI page."
```

### Session 4: Contract Engine
```
Prompt: "Build the Agent Contract engine. Contract inference from traces (Celery task).
agent.yaml schema validation. Contract versioning in Postgres.
Semantic YAML diffing. Contract UI with Monaco editor."
```

### Session 5: TraceForge
```
Prompt: "Build TraceForge — the test generation engine. Failure detection rules.
Test compilation from traces. Deterministic replay executor.
Chaos injection layer. Test suite management UI."
```

### Session 6: PR Gate
```
Prompt: "Build the GitHub PR Gate. GitHub App registration + webhook handler.
Regression suite execution on PR. Contract diffing. Economic impact computation.
GitHub Checks API posting. Gate decision logic."
```

Each session: Plan Mode first → Implement → Use subagent review → Test → Commit.

---

## Non-Functional Requirements

| Requirement | Target |
|------------|--------|
| Trace ingestion throughput | 10,000 traces/sec (ClickHouse handles this) |
| API response time (p95) | <200ms for reads, <500ms for writes |
| Replay execution time | <5 min per replay (hard timeout) |
| PR gate response | <3 min from PR event to Check posted |
| Dashboard page load | <2s (server-rendered) |
| Uptime | 99.9% (self-hosted: customer's SLA) |
| Data retention | 90 days default, configurable |
| Max trace size | 10MB per trace |
| Concurrent replays | 50 per org (configurable) |
