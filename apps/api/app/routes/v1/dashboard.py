"""Dashboard overview snapshot route.

Returns the full operator cockpit state in one request.
This is the authoritative source of truth. SSE provides live deltas.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview")
async def get_overview(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Operator cockpit snapshot.

    Returns summary stats, attention items, activity feed, and health
    in a single request. The frontend refetches this on reconnect and
    after meaningful SSE events.
    """
    org_id = user.org_id

    summary = await _build_summary(db, org_id)
    attention = await _build_attention(db, org_id)
    feed = await _build_feed(db, org_id)
    health = _build_health()

    return {
        "summary": summary,
        "attention_items": attention,
        "activity_feed": feed,
        "health": health,
        "generated_at": time.time(),
    }


async def _build_summary(db: AsyncSession, org_id: Any) -> dict[str, Any]:
    """Top-line operational summary."""
    from app.models.agent import Agent
    from app.models.gate_decision import GateDecision, GateVerdict
    from app.models.issue import Issue, IssueStatus
    from app.models.test_suite import TestRun, TestRunStatus

    # Active agents
    agent_count = (await db.execute(
        select(func.count(Agent.id)).where(
            Agent.org_id == org_id, Agent.deleted_at.is_(None),
        )
    )).scalar() or 0

    # Traces in last 24h (from ClickHouse)
    trace_count_24h = _get_trace_count_24h(org_id)

    # Running runs
    running_count = (await db.execute(
        select(func.count(TestRun.id)).where(
            TestRun.org_id == org_id,
            TestRun.status.in_([TestRunStatus.PENDING, TestRunStatus.RUNNING]),
        )
    )).scalar() or 0

    # Failed/errored runs in last 24h
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    failed_count = (await db.execute(
        select(func.count(TestRun.id)).where(
            TestRun.org_id == org_id,
            TestRun.status.in_([TestRunStatus.FAILED, TestRunStatus.ERROR]),
            TestRun.created_at >= cutoff,
        )
    )).scalar() or 0

    # Open issues
    open_issues = (await db.execute(
        select(func.count(Issue.id)).where(
            Issue.org_id == org_id,
            Issue.status != IssueStatus.RESOLVED,
        )
    )).scalar() or 0

    # Recent gate decisions (warn/manual_review)
    recent_warns = (await db.execute(
        select(func.count(GateDecision.id)).where(
            GateDecision.org_id == org_id,
            GateDecision.decision.in_([GateVerdict.WARN, GateVerdict.MANUAL_REVIEW]),
            GateDecision.created_at >= cutoff,
        )
    )).scalar() or 0

    return {
        "active_agents": agent_count,
        "traces_24h": trace_count_24h,
        "running_runs": running_count,
        "failed_runs_24h": failed_count,
        "open_issues": open_issues,
        "recent_warns_24h": recent_warns,
    }


async def _build_attention(db: AsyncSession, org_id: Any) -> list[dict[str, Any]]:
    """Prioritized actionable items."""
    from app.models.gate_decision import GateDecision, GateVerdict
    from app.models.issue import Issue, IssueSeverity, IssueStatus
    from app.models.test_suite import TestRun, TestRunStatus

    items: list[dict[str, Any]] = []

    # Failed/errored runs (highest priority)
    runs = (await db.execute(
        select(TestRun).where(
            TestRun.org_id == org_id,
            TestRun.status.in_([TestRunStatus.FAILED, TestRunStatus.ERROR]),
        ).order_by(TestRun.created_at.desc()).limit(5)
    )).scalars().all()
    for r in runs:
        items.append({
            "type": "failed_run",
            "severity": "error",
            "title": f"Run {str(r.id)[:8]} {r.status.value}",
            "summary": f"{r.failed} failed, {r.errors} errors",
            "entity_kind": "test_run",
            "entity_id": str(r.id),
            "link": f"/dashboard/tests/runs/{r.id}",
            "occurred_at": r.created_at.isoformat() if r.created_at else "",
        })

    # High/critical issues
    issues = (await db.execute(
        select(Issue).where(
            Issue.org_id == org_id,
            Issue.status != IssueStatus.RESOLVED,
            Issue.severity.in_([IssueSeverity.HIGH, IssueSeverity.CRITICAL]),
        ).order_by(Issue.created_at.desc()).limit(5)
    )).scalars().all()
    for i in issues:
        items.append({
            "type": "open_issue",
            "severity": "warning",
            "title": i.title,
            "summary": f"Severity: {i.severity.value}, {i.occurrence_count} occurrence(s)",
            "entity_kind": "issue",
            "entity_id": str(i.id),
            "link": "",
            "occurred_at": i.created_at.isoformat() if i.created_at else "",
        })

    # Warn/manual_review gate decisions
    gates = (await db.execute(
        select(GateDecision).where(
            GateDecision.org_id == org_id,
            GateDecision.decision.in_([GateVerdict.WARN, GateVerdict.MANUAL_REVIEW]),
        ).order_by(GateDecision.created_at.desc()).limit(3)
    )).scalars().all()
    for g in gates:
        items.append({
            "type": "gate_warn",
            "severity": "warning",
            "title": f"Gate: {g.decision.value}",
            "summary": g.rationale[:100] if g.rationale else "",
            "entity_kind": "gate_decision",
            "entity_id": str(g.id),
            "link": "",
            "occurred_at": g.created_at.isoformat() if g.created_at else "",
        })

    # Sort: severity first (errors > warnings > info), newest first within band
    severity_order = {"error": 0, "warning": 1, "info": 2}
    # Two-pass stable sort: first by time desc, then by severity asc
    items.sort(key=lambda x: x.get("occurred_at", ""), reverse=True)
    items.sort(key=lambda x: severity_order.get(x.get("severity", "info"), 9))

    return items[:10]


async def _build_feed(db: AsyncSession, org_id: Any) -> list[dict[str, Any]]:
    """Recent activity feed across entity types."""
    from app.models.change_set import ChangeSet
    from app.models.gate_decision import GateDecision
    from app.models.issue import Issue
    from app.models.proactive_scenario import ProactiveScenarioBatch
    from app.models.test_suite import TestRun

    items: list[dict[str, Any]] = []

    # Recent runs
    runs = (await db.execute(
        select(TestRun).where(TestRun.org_id == org_id)
        .order_by(TestRun.created_at.desc()).limit(5)
    )).scalars().all()
    for r in runs:
        items.append({
            "type": "test_run",
            "entity_kind": "test_run",
            "entity_id": str(r.id),
            "status": r.status.value if hasattr(r.status, "value") else str(r.status),
            "title": f"Run {str(r.id)[:8]}",
            "summary": f"trigger={r.trigger}, {r.total_cases} cases",
            "link": f"/dashboard/tests/runs/{r.id}",
            "occurred_at": r.created_at.isoformat() if r.created_at else "",
        })

    # Recent gate decisions
    gates = (await db.execute(
        select(GateDecision).where(GateDecision.org_id == org_id)
        .order_by(GateDecision.created_at.desc()).limit(3)
    )).scalars().all()
    for g in gates:
        items.append({
            "type": "gate_decision",
            "entity_kind": "gate_decision",
            "entity_id": str(g.id),
            "status": g.decision.value if hasattr(g.decision, "value") else str(g.decision),
            "title": f"Gate: {g.decision.value if hasattr(g.decision, 'value') else g.decision}",
            "summary": g.rationale[:80] if g.rationale else "",
            "link": "",
            "occurred_at": g.created_at.isoformat() if g.created_at else "",
        })

    # Recent issues
    issues = (await db.execute(
        select(Issue).where(Issue.org_id == org_id)
        .order_by(Issue.created_at.desc()).limit(3)
    )).scalars().all()
    for i in issues:
        items.append({
            "type": "issue",
            "entity_kind": "issue",
            "entity_id": str(i.id),
            "status": i.status.value if hasattr(i.status, "value") else str(i.status),
            "title": i.title,
            "summary": f"severity={i.severity.value if hasattr(i.severity, 'value') else i.severity}",
            "link": "",
            "occurred_at": i.created_at.isoformat() if i.created_at else "",
        })

    # Recent proactive batches
    batches = (await db.execute(
        select(ProactiveScenarioBatch).where(ProactiveScenarioBatch.org_id == org_id)
        .order_by(ProactiveScenarioBatch.created_at.desc()).limit(3)
    )).scalars().all()
    for b in batches:
        items.append({
            "type": "proactive_batch",
            "entity_kind": "proactive_batch",
            "entity_id": str(b.id),
            "status": "generated",
            "title": f"Proactive: {b.total_scenarios} scenarios",
            "summary": b.summary[:80] if b.summary else "",
            "link": "/dashboard/proactive",
            "occurred_at": b.created_at.isoformat() if b.created_at else "",
        })

    # Sort by time descending
    items.sort(key=lambda x: x.get("occurred_at", ""), reverse=True)
    return items[:15]


def _get_trace_count_24h(org_id: Any) -> int:
    """Get trace count from ClickHouse for last 24h. Best-effort."""
    try:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        result = client.query(
            "SELECT count() FROM traces "
            "WHERE org_id = %(org_id)s "
            "AND started_at >= now() - INTERVAL 24 HOUR",
            parameters={"org_id": str(org_id)},
        )
        return result.result_rows[0][0] if result.result_rows else 0
    except Exception:
        return 0


def _build_health() -> dict[str, Any]:
    """Compact service health. Best-effort."""
    try:
        from app.clickhouse import get_clickhouse
        get_clickhouse()
        ch_status = "ok"
    except Exception:
        ch_status = "error"

    try:
        import redis
        settings = get_settings()
        r = redis.from_url(settings.redis_url)
        r.ping()
        r.close()
        redis_status = "ok"
    except Exception:
        redis_status = "error"

    return {
        "postgres": "ok",  # If we got this far, Postgres works
        "clickhouse": ch_status,
        "redis": redis_status,
    }
