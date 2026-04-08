"""Proactive scenario routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.models.proactive_scenario import ProactiveScenario, ProactiveScenarioBatch
from app.repositories.proactive_scenario_repo import ProactiveScenarioRepository

router = APIRouter(prefix="/proactive", tags=["proactive"])


# --- Schemas ---


class GenerateRequest(BaseModel):
    agent_id: UUID
    change_set_id: UUID | None = None


class MaterializeRequest(BaseModel):
    scenario_id: UUID


class RunRequest(BaseModel):
    scenario_id: UUID


# --- Endpoints ---


@router.post("/generate")
async def generate_scenarios(
    payload: GenerateRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Generate proactive scenarios for an agent.

    Collects evidence from traces, faults, contracts, issues,
    and existing test coverage, then produces evidence-grounded
    scenario candidates.
    """
    from app.models.agent import Agent
    from app.models.issue import Issue, IssueStatus
    from app.services.proactive.scenario_engine import EvidenceContext, generate_scenarios

    # Verify agent belongs to org
    agent = await db.execute(
        select(Agent).where(
            Agent.id == payload.agent_id,
            Agent.org_id == user.org_id,
            Agent.deleted_at.is_(None),
        )
    )
    agent_obj = agent.scalar_one_or_none()
    if not agent_obj:
        raise NotFoundError("Agent", str(payload.agent_id))

    # Collect evidence — track failures so the response is honest
    evidence_warnings: list[str] = []
    fault_taxonomy, ft_err = _get_fault_taxonomy_safe(user.org_id, payload.agent_id)
    if ft_err:
        evidence_warnings.append(ft_err)
    recent_traces, tr_err = _get_recent_traces_safe(user.org_id, payload.agent_id)
    if tr_err:
        evidence_warnings.append(tr_err)
    existing_cases = await _get_existing_case_info(db, user.org_id, payload.agent_id)
    contract = await _get_latest_contract(db, user.org_id, payload.agent_id)
    open_issues = await _get_open_issues(db, user.org_id, payload.agent_id)
    change_context = await _get_change_context(db, user.org_id, payload.change_set_id)

    # Determine fidelity limits from agent description heuristics
    desc_lower = (agent_obj.description or "").lower()
    is_multi_turn = any(kw in desc_lower for kw in ("multi-turn", "conversation", "chat", "dialogue"))

    ctx = EvidenceContext(
        org_id=str(user.org_id),
        agent_id=str(payload.agent_id),
        agent_name=agent_obj.name,
        fault_taxonomy=fault_taxonomy,
        existing_case_trace_ids=existing_cases["trace_ids"],
        existing_case_count=existing_cases["count"],
        contract=contract,
        open_issues=open_issues,
        recent_traces=recent_traces,
        change_categories=change_context.get("categories") if change_context else None,
        changed_files=change_context.get("files") if change_context else None,
        is_multi_turn=is_multi_turn,
    )

    seeds = generate_scenarios(ctx)

    # Persist batch + scenarios
    repo = ProactiveScenarioRepository(db)
    batch = await repo.create_batch(
        org_id=user.org_id,
        agent_id=payload.agent_id,
        change_set_id=payload.change_set_id,
        generation_mode="full" if not payload.change_set_id else "change_scoped",
        summary=f"Generated {len(seeds)} scenario(s) for {agent_obj.name}",
    )

    scenarios: list[dict[str, Any]] = []
    for seed in seeds:
        s = await repo.create_scenario(
            batch_id=batch.id,
            org_id=user.org_id,
            agent_id=payload.agent_id,
            title=seed.title,
            description=seed.description,
            priority=seed.priority,
            risk_score=seed.risk_score,
            source_types=[seed.source_type],
            rationale=seed.rationale,
            evidence_refs=seed.evidence_refs,
            draft_case=seed.draft_case,
            baseline_trace_ids=seed.baseline_trace_ids,
            change_set_id=payload.change_set_id,
        )
        scenarios.append(_scenario_response(s))

    await repo.set_batch_count(batch, len(seeds))

    # Publish live event
    from app.routes.v1.events import publish_event
    await publish_event(str(user.org_id), "proactive_generated", {
        "entity_kind": "proactive_batch",
        "entity_id": str(batch.id),
        "title": f"Proactive: {len(seeds)} scenario(s) generated",
        "summary": f"agent={agent_obj.name}",
        "agent_id": str(payload.agent_id),
    })

    response: dict[str, Any] = {
        "batch_id": str(batch.id),
        "total_scenarios": len(scenarios),
        "scenarios": scenarios,
    }
    if evidence_warnings:
        response["evidence_warnings"] = evidence_warnings
    return response


@router.get("/batches")
async def list_batches(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    agent_id: UUID | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    repo = ProactiveScenarioRepository(db)
    batches = await repo.list_batches(user.org_id, agent_id=agent_id, limit=limit)
    return {
        "items": [
            {
                "id": str(b.id),
                "agent_id": str(b.agent_id),
                "change_set_id": str(b.change_set_id) if b.change_set_id else None,
                "generation_mode": b.generation_mode,
                "total_scenarios": b.total_scenarios,
                "summary": b.summary,
                "created_at": b.created_at.isoformat() if b.created_at else "",
            }
            for b in batches
        ]
    }


@router.get("/scenarios/{scenario_id}")
async def get_scenario(
    scenario_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = ProactiveScenarioRepository(db)
    s = await repo.get_scenario(scenario_id, user.org_id)
    if not s:
        raise NotFoundError("ProactiveScenario", str(scenario_id))
    return _scenario_response(s)


@router.get("/scenarios")
async def list_scenarios(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    agent_id: UUID | None = None,
    batch_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    repo = ProactiveScenarioRepository(db)
    if batch_id:
        scenarios = await repo.list_scenarios_for_batch(batch_id, user.org_id)
    elif agent_id:
        scenarios = await repo.list_scenarios_for_agent(user.org_id, agent_id, limit=limit)
    else:
        # List all for org (via agent_id=None fallback)
        result = await db.execute(
            select(ProactiveScenario)
            .where(ProactiveScenario.org_id == user.org_id)
            .order_by(ProactiveScenario.created_at.desc())
            .limit(limit)
        )
        scenarios = list(result.scalars().all())
    return {"items": [_scenario_response(s) for s in scenarios]}


@router.post("/materialize")
async def materialize(
    payload: MaterializeRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Materialize a proactive scenario into a real test case.

    Idempotent: if the scenario is already materialized, returns the
    existing case instead of creating a duplicate.
    """
    from app.services.proactive.materializer import materialize_scenario

    repo = ProactiveScenarioRepository(db)
    scenario = await repo.get_scenario(payload.scenario_id, user.org_id)
    if not scenario:
        raise NotFoundError("ProactiveScenario", str(payload.scenario_id))

    # Idempotent: already materialized
    if scenario.materialized_case_id:
        return {
            "scenario_id": str(scenario.id),
            "case_id": str(scenario.materialized_case_id),
            "suite_id": "",
            "status": "already_materialized",
        }

    try:
        case = await materialize_scenario(db, scenario)
    except ValueError as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(e))

    from app.routes.v1.events import publish_event
    await publish_event(str(user.org_id), "proactive_materialized", {
        "entity_kind": "proactive_scenario",
        "entity_id": str(scenario.id),
        "title": f"Scenario materialized: {scenario.title[:60]}",
        "scenario_id": str(scenario.id),
    })

    return {
        "scenario_id": str(scenario.id),
        "case_id": str(case.id),
        "suite_id": str(case.suite_id),
        "status": "materialized",
    }


@router.post("/run")
async def run_scenario(
    payload: RunRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run a materialized proactive scenario through the existing test flow.

    Creates a scenario-scoped TestRun (total_cases=1 for just this case)
    and dispatches actual execution via the same path as suite runs.
    """
    import asyncio

    from app.feature_flags import FeatureFlags
    from app.models.test_suite import TestRun
    from app.services.proactive.materializer import get_or_create_proactive_suite
    from app.services.test_service import TestService

    repo = ProactiveScenarioRepository(db)
    scenario = await repo.get_scenario(payload.scenario_id, user.org_id)
    if not scenario:
        raise NotFoundError("ProactiveScenario", str(payload.scenario_id))
    if not scenario.materialized_case_id:
        raise NotFoundError("Scenario not materialized yet", str(payload.scenario_id))

    # Reject duplicate: if last_run_id exists and that run is still active, return it
    if scenario.last_run_id:
        from app.models.test_suite import TestRun as TR
        er = await db.execute(
            select(TR).where(TR.id == scenario.last_run_id)
        )
        existing_run = er.scalar_one_or_none()
        if existing_run and existing_run.status.value in ("pending", "running"):
            return {
                "scenario_id": str(scenario.id),
                "run_id": str(existing_run.id),
                "suite_id": str(existing_run.suite_id),
                "status": "already_running",
                "message": f"Run {existing_run.id} is still {existing_run.status.value}. Poll GET /tests/runs/{existing_run.id} for status.",
            }

    suite = await get_or_create_proactive_suite(db, user.org_id, scenario.agent_id)

    # Create a scenario-scoped run (1 case, not the whole suite)
    run = TestRun(
        suite_id=suite.id,
        org_id=user.org_id,
        trigger="proactive",
        total_cases=1,
    )
    db.add(run)
    await db.flush()
    await repo.set_last_run(scenario, run.id)

    # Actually dispatch execution
    if FeatureFlags.use_temporal_workflow():
        from app.config import get_settings
        from app.temporal import get_temporal_client
        from app.workflows_shared import SuiteRunInput

        settings = get_settings()
        client = await get_temporal_client()
        await client.start_workflow(
            "SuiteRunWorkflow",
            SuiteRunInput(
                org_id=str(user.org_id),
                suite_id=str(suite.id),
                run_id=str(run.id),
                trigger="proactive",
                case_ids=[str(scenario.materialized_case_id)],
            ),
            id=f"proactive-run-{run.id}",
            task_queue=settings.temporal_task_queue,
        )
    else:
        # Legacy path: fire-and-forget execution
        service = TestService(db)
        loop = asyncio.get_running_loop()
        target_case_ids = [str(scenario.materialized_case_id)]

        async def _run():
            try:
                await loop.run_in_executor(
                    None, service.run_suite_sync,
                    user.org_id, suite.id, str(run.id), target_case_ids,
                )
            except Exception:
                import logging
                logging.getLogger("tracq.proactive").exception("Proactive run %s failed", run.id)

        asyncio.create_task(_run())

    from app.routes.v1.events import publish_event
    await publish_event(str(user.org_id), "run_dispatched", {
        "entity_kind": "test_run",
        "entity_id": str(run.id),
        "title": f"Proactive run dispatched: {scenario.title[:60]}",
        "status": "pending",
        "run_id": str(run.id),
        "scenario_id": str(scenario.id),
    })

    return {
        "scenario_id": str(scenario.id),
        "run_id": str(run.id),
        "suite_id": str(suite.id),
        "status": "dispatched",
        "message": f"Proactive run dispatched. Poll GET /tests/runs/{run.id} for status.",
    }


# --- Helpers ---


def _scenario_response(s: ProactiveScenario) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "batch_id": str(s.batch_id),
        "agent_id": str(s.agent_id),
        "change_set_id": str(s.change_set_id) if s.change_set_id else None,
        "title": s.title,
        "description": s.description,
        "priority": s.priority,
        "risk_score": s.risk_score,
        "status": s.status.value if hasattr(s.status, "value") else str(s.status),
        "source_types": s.source_types,
        "rationale": s.rationale,
        "evidence_refs": s.evidence_refs,
        "baseline_trace_ids": s.baseline_trace_ids,
        "materialized_case_id": str(s.materialized_case_id) if s.materialized_case_id else None,
        "last_run_id": str(s.last_run_id) if s.last_run_id else None,
        "draft_case_summary": {
            "has_captured_state": bool(s.draft_case.get("captured_state")),
            "has_assertions": bool(s.draft_case.get("assertions")),
            "has_chaos_config": bool(s.draft_case.get("chaos_config")),
        } if s.draft_case else {},
        "created_at": s.created_at.isoformat() if s.created_at else "",
    }


def _get_fault_taxonomy_safe(org_id: UUID, agent_id: UUID) -> tuple[dict, str | None]:
    """Get fault taxonomy. Returns (data, error_message)."""
    try:
        from app.services.fault_taxonomy import get_fault_taxonomy
        return get_fault_taxonomy(org_id, agent_id), None
    except Exception as e:
        return {}, f"Fault taxonomy unavailable: {str(e)[:200]}"


def _get_recent_traces_safe(org_id: UUID, agent_id: UUID) -> tuple[list[dict], str | None]:
    """Get recent traces from ClickHouse. Returns (data, error_message)."""
    try:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        result = client.query(
            "SELECT trace_id, status, total_cost_usd, started_at, "
            "input_preview, output_preview, system_prompt, "
            "tool_definitions, full_input, full_output "
            "FROM traces "
            "WHERE org_id = %(org_id)s AND agent_id = %(agent_id)s "
            "ORDER BY started_at DESC LIMIT 20",
            parameters={"org_id": str(org_id), "agent_id": str(agent_id)},
        )

        traces = []
        for row in result.result_rows:
            trace_id = row[0]
            # Get tool calls for this trace
            tc_result = client.query(
                "SELECT tool_name, status_code, latency_ms "
                "FROM tool_calls WHERE trace_id = %(tid)s AND org_id = %(org_id)s",
                parameters={"tid": trace_id, "org_id": str(org_id)},
            )
            tool_calls = [
                {"tool_name": r[0], "status_code": r[1], "latency_ms": r[2]}
                for r in tc_result.result_rows
            ]
            # Parse tool_definitions from JSON string to list
            raw_tool_defs = row[7] if len(row) > 7 else "[]"
            try:
                import json as _json
                tool_defs = _json.loads(raw_tool_defs) if isinstance(raw_tool_defs, str) else raw_tool_defs
                if not isinstance(tool_defs, list):
                    tool_defs = []
            except (ValueError, TypeError):
                tool_defs = []

            traces.append({
                "trace_id": trace_id,
                "status": row[1],
                "total_cost_usd": row[2],
                "started_at": str(row[3]),
                "input_preview": row[4] if len(row) > 4 else "",
                "output_preview": row[5] if len(row) > 5 else "",
                "system_prompt": row[6] if len(row) > 6 else "",
                "tool_definitions": tool_defs,
                "full_input": row[8] if len(row) > 8 else "",
                "full_output": row[9] if len(row) > 9 else "",
                "tool_calls": tool_calls,
            })
        return traces, None
    except Exception as e:
        return [], f"Trace fetch unavailable: {str(e)[:200]}"


async def _get_existing_case_info(db: AsyncSession, org_id: UUID, agent_id: UUID) -> dict:
    """Get existing test case info for coverage gap detection."""
    from app.models.test_suite import TestCase, TestSuite

    result = await db.execute(
        select(TestCase.source_trace_id)
        .join(TestSuite, TestCase.suite_id == TestSuite.id)
        .where(TestSuite.org_id == org_id, TestSuite.agent_id == agent_id)
    )
    trace_ids = [r[0] for r in result if r[0]]
    return {"trace_ids": trace_ids, "count": len(trace_ids)}


async def _get_latest_contract(db: AsyncSession, org_id: UUID, agent_id: UUID) -> dict | None:
    """Get the latest contract for an agent."""
    from app.models.contract import AgentContract

    result = await db.execute(
        select(AgentContract)
        .where(AgentContract.org_id == org_id, AgentContract.agent_id == agent_id)
        .order_by(AgentContract.version.desc())
        .limit(1)
    )
    contract = result.scalar_one_or_none()
    return contract.parsed if contract and contract.parsed else None


async def _get_open_issues(db: AsyncSession, org_id: UUID, agent_id: UUID) -> list[dict]:
    """Get open issues related to an agent."""
    from app.models.issue import Issue, IssueStatus
    from sqlalchemy.dialects.postgresql import JSONB

    result = await db.execute(
        select(Issue)
        .where(
            Issue.org_id == org_id,
            Issue.status != IssueStatus.RESOLVED,
        )
        .order_by(Issue.created_at.desc())
        .limit(10)
    )
    issues = list(result.scalars().all())
    return [
        {
            "id": str(i.id),
            "title": i.title,
            "severity": i.severity.value if hasattr(i.severity, "value") else str(i.severity),
            "evidence_summary": i.evidence_summary,
            "affected_agent_ids": i.affected_agent_ids,
        }
        for i in issues
        if str(agent_id) in [str(a) for a in (i.affected_agent_ids or [])]
    ]


async def _get_change_context(db: AsyncSession, org_id: UUID, change_set_id: UUID | None) -> dict | None:
    """Get change set context if a change_set_id is provided."""
    if not change_set_id:
        return None

    from app.models.change_set import ChangeSet

    result = await db.execute(
        select(ChangeSet).where(
            ChangeSet.id == change_set_id,
            ChangeSet.org_id == org_id,
        )
    )
    cs = result.scalar_one_or_none()
    if not cs:
        return None

    summary = cs.classification_summary or {}
    return {
        "categories": summary.get("top_categories", []),
        "files": [],  # Could be enriched from ChangeSetFiles
    }
