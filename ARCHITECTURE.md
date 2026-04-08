# Tracq — Architecture Specification

**Version:** 2.0 — GPT 5.4 Service-by-Service Blueprint
**Status:** Approved. All implementation decisions must reference this document.

## Operating Thesis

Tracq is the **control plane for AI-agent change risk**.

Core loop:
```
production truth → evidence bundle → replay artifact → verifier mesh
→ change intelligence → run plan → gate decision → override/remediation
```

Everything that does not strengthen that loop is secondary.

---

## Day-1 Topology

```
┌─────────────┐  ┌────────────────────┐  ┌──────────────┐
│  tracq-web  │  │ tracq-controlplane │  │ tracq-workers│
│  (Next.js)  │  │ (FastAPI monolith) │  │  (Temporal)  │
└──────┬──────┘  └────────┬───────────┘  └──────┬───────┘
       │                  │                      │
       └──────────────────┼──────────────────────┘
                          │
    ┌─────────┬───────────┼───────────┬──────────┐
    │         │           │           │          │
┌───┴───┐ ┌──┴───┐ ┌────┴────┐ ┌───┴────┐ ┌──┴──────┐
│Postgres│ │Click │ │S3/MinIO │ │Temporal│ │FalkorDB │
│       │ │House │ │         │ │Server  │ │         │
└───────┘ └──────┘ └─────────┘ └────────┘ └─────────┘
    ┌─────────┬───────────┬──────────┐
    │         │           │          │
┌───┴───┐ ┌──┴──┐ ┌─────┴────┐ ┌──┴───┐
│OpenFGA│ │ OPA │ │   IdP    │ │OTel  │
│       │ │     │ │(ZITADEL) │ │Coll. │
└───────┘ └─────┘ └──────────┘ └──────┘
```

**Explicitly NOT:** 14 microservices, Celery as control plane, in-memory event buses, custom JWT/localStorage auth.

---

## System of Record

| Store | Role | Authoritative For |
|-------|------|-------------------|
| **Postgres** | Control-plane truth | Principals, agents, contracts, runs, decisions, issues, approvals |
| **S3/MinIO** | Immutable artifacts | Evidence bundles, replay artifacts, large raw payloads |
| **ClickHouse** | Analytical projections | Time-series metrics, baseline distributions, cost projections |
| **FalkorDB** | Derived intelligence | Graph relations, temporal reasoning — NEVER authoritative |

---

## Core Entities

| Entity | Store | Lifecycle |
|--------|-------|-----------|
| `Principal` | Postgres | active → suspended → deleted |
| `Agent` | Postgres | draft → active → deprecated |
| `ChangeSet` | Postgres | received → classified → planned → decided |
| `Trace` | Postgres meta + S3 bundle | received → normalized → projected → compiled |
| `EvidenceBundle` | S3 (immutable) | immutable |
| `ReplayArtifact` | S3 + Postgres manifest | compiled → validated → runnable → deprecated |
| `ContractVersion` | Postgres | draft → promoted → enforced → superseded |
| `RunPlan` | Postgres | draft → approved → dispatched → closed |
| `Run` | Postgres | pending → running → completed/failed/cancelled |
| `VerifierResult` | Postgres summary + S3 detail | produced → aggregated → archived |
| `BaselineSnapshot` | Postgres manifest + CH data | materialized → active → superseded |
| `GateDecision` | Postgres | open → final → overridden |
| `ApprovalRequest` | Postgres | pending → approved/rejected/expired |
| `Override` | Postgres | immutable after resolution |
| `Issue` | Postgres | open → investigating → mitigated → resolved |
| `Cluster` | Postgres | forming → active → merged/retired |
| `RemediationPlan` | Postgres | draft → accepted → executed → validated |

---

## OSS Decision Table

| Component | Decision | Tracq Still Owns |
|-----------|----------|-----------------|
| **Temporal** | Adopt — workflow orchestration | Workflow definitions, run state machines, retry/compensation policy |
| **OTel Collector** | Adopt — OTLP ingestion | Evidence schema, bundle compiler, routing policy |
| **OpenFGA** | Adopt — relationship authz | Authorization model, resource taxonomy, approval semantics |
| **OPA** | Adopt — gate/business policy | Policy vocabulary, gate semantics, policy authoring UX |
| **ZITADEL/IdP** | Adopt — authn | Principal mapping, service accounts, org identity |
| **DeepEval** | Adopt as metric adapter | Verifier registry, confidence aggregation, block/warn semantics |
| **Phoenix/Langfuse** | Interop only | Control plane, replay, change intelligence, gates |
| **Graphiti/FalkorDB** | Derived intelligence | Graph schema, projector logic, risk reasoning |
| Celery | **Do NOT use** as control plane | — |
| Custom auth/policy/workflow | **Do NOT build** | — |

---

## Compatibility Profiles

| Tier | Agent Type | Fidelity | Gate Eligible | Badge |
|------|-----------|----------|---------------|-------|
| **A** | Sync tool agents | ≥98% | Blocker | Green |
| **B** | Multi-turn assistants | ≥95% | Blocker if fidelity passes | Green/Yellow |
| **C** | Workflow agents | ≥90% | Warn default | Yellow |
| **D** | Multi-agent systems | ≥75% | Warn only | Red |

---

## Three Critical Workflows

### 1. Ingest → Compile → Cluster → Suite Update
Trace arrives → validate → immutable EvidenceBundle in S3 → Trace row in Postgres → ClickHouse projections → compile classifier → Replay Artifact Compiler → baseline check → cluster assignment → suite update decision → audit

### 2. PR → Change Intelligence → Run Plan → Gate Decision → Override
PR webhook → ChangeSet → diff classification (prompt/tool/model/retrieval/memory/budget changes) → historical failure + baseline + contract lookup → RunPlan with targeted artifacts + verifiers → Temporal dispatch → Verifier Mesh aggregation → Gate Decision (pass/warn/block/manual_review) → explainable PR report → optional ApprovalRequest → Override

### 3. Failed Gate → Issue → Remediation → Suite/Contract Update
Blocking decision → Issue creation → link runs/clusters/traces/PRs/contracts → hypothesis generation → RemediationPlan → human accept/edit/reject → new suite entries + contract drafts + rerun plans → validating rerun → close only after validation or governed override

---

## Replace vs Evolve Map

| Module | Decision | New Home |
|--------|----------|----------|
| `auth.py`, `schemas/auth.py`, `auth.tsx` | **Replace** | IdP adapter |
| `dependencies.py` | **Replace** | Identity + AuthZ plane |
| `routes/tests.py` dispatch | **Replace** | Temporal-backed RunPlan API |
| `routes/events.py` | **Replace** | Persisted event stream |
| `routes/autonomous_agents.py` | **Delete from core** | Internal tooling later |
| `test_service.py` | **Split** | RunPlan Builder + Verifier Aggregator |
| `traceforge.py` | **Evolve** | Replay Artifact Compiler |
| `simulation/engine.py` | **Split** | Replay Runtime + Perturbation Engine |
| `simulation/assertion_engine.py` | **Evolve** | Verifier in mesh |
| `simulation/contract_validator.py` | **Replace** | Contract Plane policy projection |
| `fault_taxonomy.py` | **Evolve** | Perturbation Intelligence |
| `world_model.py` | **Evolve/demote** | Derived Intelligence projector |
| `contract_inference.py` | **Evolve** | Contract Plane inference jobs |
| `SDK async_client.py` | **Evolve** | OTel-first facade |
| `SDK client.py` | **Deprecate** | Thin sync wrapper |
| `SDK otel_exporter.py` | **Evolve heavily** | Primary ingest path |
| `apps/worker` (Celery) | **Replace** | Temporal worker package |

---

## Migration Stages

### Stage 1: Trust Kernel Foundation
- EvidenceBundle + ReplayArtifact entities
- Temporal scaffolding
- IdP abstraction layer
- OpenFGA model + OPA scaffold
- Verifier registry abstraction
- Dual-write adapters (legacy + new paths)
- Feature-flagged per tenant

### Stage 2: Durable Control Plane + Real Auth
- Temporal-backed suite runs
- OIDC sessions + service accounts
- OpenFGA authz + OPA gate policy
- Compatibility profile evaluator
- Legacy auth as bootstrap-only fallback

### Stage 3: Change Intelligence + PR Warn Mode
- GitHub App + ChangeSet entity
- Diff classifier + targeted run plans
- Warn-mode gate decisions
- Issue/cluster/remediation objects

### Stage 4: Enforcement + Proactive Intelligence
- Block mode with published false-positive metrics
- Approval/override workflows
- Derived graph projector
- Proactive scenario generation
- Benchmark packs + tier badges

---

## Acceptance Metrics

| Metric | Target |
|--------|--------|
| Block-mode false positive rate | < 1% |
| Warn-mode false positive rate | < 3% |
| Tier A replay fidelity | ≥ 98% |
| Lost critical runs across restarts | 0 |
| Privileged endpoints with authz tests | 100% |
| Gate/override actions with audit event | 100% |
| p95 PR open to warn decision | < 10 min targeted |
| Blocker decisions on unsupported profiles | 0% |
| Eligible failure to replay artifact | < 5 min p95 |
