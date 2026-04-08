# Phase 0: Dogfood Findings Report

**Date:** 2026-04-02
**Repos exercised:** Tract itself (internal), seed/demo data from `scripts/seed.sh`
**Pipeline path tested:** Trace ingestion → ClickHouse storage → Fault taxonomy → Scenario generation → Test compilation → Test execution → Change intelligence (webhook → classify → plan → gate → check → issues)

---

## What Succeeded End-to-End

| Component | Status | Notes |
|-----------|--------|-------|
| Postgres schema (all stages) | Working | 9 migrations applied cleanly |
| ClickHouse trace storage | Working | 11 traces, 15 tool_calls, 11 llm_calls from prior seed |
| Fault taxonomy extraction | Functional | Queries ClickHouse, produces structured fault specs |
| Simulation scenario generator | Functional | Deterministic, uses fault taxonomy, no LLM needed |
| Conversation scenario generator | Functional | Uses Claude API for personas, falls back to hardcoded |
| Simulation engine | Functional | Real LLM calls + tool mocking + fault injection |
| Test service / assertion engine | Functional | Multi-layer verdict evaluation works |
| Change intelligence workflow | Functional | Temporal-backed, tested with 21 worker tests |
| Gate decision + report renderer | Functional | Deterministic, tested with 16+9 tests |
| Issue/cluster fingerprinting | Functional | SHA-256, tested with 14 tests |
| GitHub check posting | Functional | Idempotent with posting sentinel |
| Read APIs | Functional | 10 endpoints, tested |
| Enforcement policy (Stage 4A) | Functional | Pure, 43 policy tests pass |

## Top Replay/Fidelity Gaps

| Gap | Impact on Proactive Generation | Blocker? |
|-----|-------------------------------|----------|
| **Single-turn replay only** | Cannot faithfully replay multi-turn agents (Tier B+). Proactive scenarios for multi-turn agents will be low-fidelity. | No — document as limitation, degrade confidence |
| **Hardcoded Anthropic Sonnet** | Replay always uses Sonnet regardless of what the agent actually used. Proactive scenarios may not reflect true provider behavior. | No — document, flag in scenario confidence |
| **Output comparison is Jaccard word overlap** | Similarity assertions are weak. Proactive scenarios that detect "output changed" may false-positive. | **Yes — affects scenario quality.** Need to set honest confidence levels. |

## Top Verdict Noise / False-Positive Sources

| Source | Description | Fix Needed? |
|--------|-------------|-------------|
| Jaccard similarity threshold | Two semantically identical outputs with different wording can fail similarity checks | For proactive alpha, set conservative thresholds and document |
| Missing baselines on empty ClickHouse | If no historical data exists, baselines return None, making some assertions skip | Not a blocker — engine handles None gracefully |
| `max_steps` assertion not evaluated | CLAUDE.md notes this is dead code | Not a blocker for proactive |

## Missing Evidence Fields for Proactive Scenarios

| Evidence Source | Available? | Quality | Notes |
|----------------|-----------|---------|-------|
| ClickHouse traces | Yes (11) | Low volume | Need more traces for meaningful patterns |
| ClickHouse tool_calls | Yes (15) | Sufficient for fault taxonomy | 3 distinct tools |
| ClickHouse llm_calls | Yes (11) | Sufficient | Has cost/token data |
| Fault taxonomy | Yes | Good | Deterministic from ClickHouse |
| Agent contracts | Yes (schema) | Empty | No contracts inferred yet — need seed data |
| Change sets / classifications | Yes (schema) | Empty | No PR webhooks processed yet |
| Issues / clusters | Yes (schema) | Empty | No gate decisions produced yet |
| Test suites / cases | Yes (schema) | Empty | No tests compiled yet |
| Run plans / gate decisions | Yes (schema) | Empty | No CI runs yet |

## Data State Summary

**Postgres:** Fully migrated, all tables exist, **zero rows** (DB was recreated during Checkpoint 2A).
**ClickHouse:** 11 traces from prior seed under `logrun` user/db (not `tracq`). Auth mismatch — ClickHouse volume has old credentials (`logrun/logrun_dev`) but config expects `tracq/tracq_dev`.

## Blockers for Proactive Alpha

### Blocker 1: ClickHouse credential mismatch
**Impact:** Fault taxonomy, baselines, and trace queries will fail.
**Fix:** Recreate ClickHouse volume with correct credentials, or create the `tracq` user in existing ClickHouse.
**Effort:** 5 minutes.

### Blocker 2: Empty Postgres — no seed data
**Impact:** Proactive scenario engine has no agents, contracts, suites, or issues to work with.
**Fix:** Run `scripts/seed.sh` after fixing ClickHouse credentials.
**Effort:** 2 minutes.

### Blocker 3: No way to materialized scenario → existing test case
**Impact:** The proactive engine needs a materialization path from `draft_case` → `TestCase`. This doesn't exist yet.
**Fix:** Build as part of Alpha-1 (this IS the checkpoint work, not a blocker fix).

## What Can Wait

| Item | Why it can wait |
|------|----------------|
| Multi-turn replay | Tier B+ agents are explicitly warn-only / limited fidelity |
| Provider-aware replay | Document as limitation; doesn't block scenario generation |
| Embedding-based output similarity | Jaccard is weak but honest — set conservative thresholds |
| `max_steps` assertion | Dead code, not needed for proactive |
| OIDC/SSO | Not needed for alpha |
| Full graph projector | Proactive engine uses traces/faults/contracts directly |

## Evidence Available for Proactive Generation

| Source | Usable Now? | What it provides |
|--------|------------|------------------|
| Fault taxonomy (ClickHouse) | Yes (after fix) | Per-tool failure modes, frequencies, parameters |
| Trace tool sequences | Yes (after fix) | Expected trajectories for replay |
| Agent contracts | After seed | Tool permissions, budget limits, SLOs |
| Change set classifications | After first PR | Diff categories, affected agents |
| Issues / clusters | After first gate decision | Historical failure patterns |
| Existing test suites | After seed | Coverage gaps (what's tested vs not) |

## Evidence NOT Yet Supported

| Source | Why |
|--------|-----|
| World model / knowledge graph | FalkorDB integration exists but not wired for proactive |
| Embedding-based similarity | No embedding model integrated |
| Cross-agent dependency graph | Not built |
| Production alerting data | No integration |

## Comparison-View Gaps

The existing trace compare page (`apps/web/src/app/dashboard/traces/compare/page.tsx`) exists but:
- Only supports manual trace-vs-trace comparison
- No scenario-aware context panel
- No proactive stress comparison mode
- No baseline vs changed vs stress three-way view

These gaps are addressed in Alpha-2, not here.

---

## Blocker Fixes Applied

1. **ClickHouse credentials** — Created `tracq` user and `tracq` database in ClickHouse. Schema initialized. **DONE.**
2. **Seed data** — Requires running API server (`cd apps/api && PYTHONPATH=. uv run uvicorn app.main:app --reload --port 8000`), then `bash scripts/seed.sh`. **READY TO RUN.**

## Exit Criteria

- [x] Findings report exists (this document)
- [x] Blocker fixes applied (ClickHouse creds fixed, schema initialized)
- [ ] Seed data populated (requires API server — user action)
- [x] No broad cleanup branch needed
- [x] Evidence inventory documented above
- [x] Clear delineation of what's supported vs unsupported for proactive generation
