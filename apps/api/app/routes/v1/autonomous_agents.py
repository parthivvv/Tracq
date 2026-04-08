"""Autonomous agent API routes.

Trigger and monitor Tracq's autonomous agents:
- RootCauseAgent: Analyze failures and find root causes
- TestExplorerAgent: Explore failure surfaces and generate tests
- ImprovementAgent: Monitor health and maintain test suites
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.middleware.rate_limit import limiter

logger = logging.getLogger("tracq.agents.routes")

router = APIRouter(prefix="/autonomous", tags=["autonomous-agents"])


# --- Request models ---


class RootCauseRequest(BaseModel):
    agent_id: UUID
    trace_id: str | None = None
    description: str = ""
    hours_back: int = Field(default=24, ge=1, le=168)


class ExploreRequest(BaseModel):
    agent_id: UUID
    focus: str = ""
    max_iterations: int = Field(default=25, ge=5, le=50)


class ImprovementRequest(BaseModel):
    agent_id: UUID


# Run storage: org-scoped, keyed by run_id
# TODO: Move to Postgres/Redis for multi-instance deployment
_agent_runs: dict[str, dict[str, Any]] = {}


# --- Routes ---


@router.post("/root-cause", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute")
async def trigger_root_cause(
    request: Request,
    payload: RootCauseRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Trigger root cause analysis for an agent's failures.

    Optionally provide a specific trace_id to analyze, or let the agent
    find the most impactful recent failures automatically.
    """
    from app.services.agents.root_cause import RootCauseAgent

    agent = RootCauseAgent(org_id=user.org_id, agent_id=payload.agent_id)

    task_description = "Analyze recent failures and find root causes."
    if payload.trace_id:
        task_description = f"Analyze trace {payload.trace_id} and find the root cause."
    if payload.description:
        task_description += f"\n\nAdditional context: {payload.description}"

    context = {
        "agent_id": str(payload.agent_id),
        "org_id": str(user.org_id),
        "hours_back": payload.hours_back,
    }
    if payload.trace_id:
        context["trace_id"] = payload.trace_id

    run_id = f"rca_{payload.agent_id}_{asyncio.get_event_loop().time():.0f}"
    _agent_runs[run_id] = {"status": "running", "agent_type": "root_cause", "org_id": str(user.org_id)}

    async def _execute() -> None:
        try:
            result = await agent.run(task_description, context)
            _agent_runs[run_id] = {
                "status": "completed",
                "agent_type": "root_cause",
                "result": result.to_dict(),
            }
        except Exception:
            logger.exception("RootCauseAgent run %s failed", run_id)
            _agent_runs[run_id] = {
                "status": "error",
                "agent_type": "root_cause",
                "error": "Agent execution failed",
            }

    asyncio.create_task(_execute())

    return {
        "run_id": run_id,
        "status": "running",
        "agent_type": "root_cause",
        "message": "Root cause analysis started. Poll GET /autonomous/runs/{run_id} for results.",
    }


@router.post("/explore", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("3/minute")
async def trigger_exploration(
    request: Request,
    payload: ExploreRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Trigger autonomous test exploration for an agent.

    The explorer will understand the agent, identify coverage gaps,
    generate and run tests, and produce a failure map.
    """
    from app.services.agents.test_explorer import TestExplorerAgent

    agent = TestExplorerAgent(org_id=user.org_id, agent_id=payload.agent_id)
    agent.max_iterations = payload.max_iterations

    task_description = (
        "Explore this agent's failure surface. Understand its tools and behavior, "
        "check existing test coverage, identify gaps, generate targeted tests, "
        "and produce a comprehensive failure map."
    )
    if payload.focus:
        task_description += f"\n\nFocus area: {payload.focus}"

    context = {
        "agent_id": str(payload.agent_id),
        "org_id": str(user.org_id),
    }

    run_id = f"explore_{payload.agent_id}_{asyncio.get_event_loop().time():.0f}"
    _agent_runs[run_id] = {"status": "running", "agent_type": "test_explorer", "org_id": str(user.org_id)}

    async def _execute() -> None:
        try:
            result = await agent.run(task_description, context)
            _agent_runs[run_id] = {
                "status": "completed",
                "agent_type": "test_explorer",
                "result": result.to_dict(),
            }
        except Exception:
            logger.exception("TestExplorerAgent run %s failed", run_id)
            _agent_runs[run_id] = {
                "status": "error",
                "agent_type": "test_explorer",
                "error": "Agent execution failed",
            }

    asyncio.create_task(_execute())

    return {
        "run_id": run_id,
        "status": "running",
        "agent_type": "test_explorer",
        "message": "Test exploration started. Poll GET /autonomous/runs/{run_id} for results.",
    }


@router.post("/improve", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute")
async def trigger_improvement(
    request: Request,
    payload: ImprovementRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Trigger continuous improvement analysis for an agent.

    Monitors health, detects anomalies, maintains test coverage,
    and produces actionable improvement recommendations.
    """
    from app.services.agents.improvement import ImprovementAgent

    agent = ImprovementAgent(org_id=user.org_id, agent_id=payload.agent_id)

    task_description = (
        "Run a continuous improvement check for this agent. "
        "Check health metrics, detect anomalies, review test coverage, "
        "generate tests for uncovered failures, retire stale tests, "
        "and produce an improvement report."
    )

    context = {
        "agent_id": str(payload.agent_id),
        "org_id": str(user.org_id),
    }

    run_id = f"improve_{payload.agent_id}_{asyncio.get_event_loop().time():.0f}"
    _agent_runs[run_id] = {"status": "running", "agent_type": "improvement", "org_id": str(user.org_id)}

    async def _execute() -> None:
        try:
            result = await agent.run(task_description, context)
            _agent_runs[run_id] = {
                "status": "completed",
                "agent_type": "improvement",
                "result": result.to_dict(),
            }
        except Exception:
            logger.exception("ImprovementAgent run %s failed", run_id)
            _agent_runs[run_id] = {
                "status": "error",
                "agent_type": "improvement",
                "error": "Agent execution failed",
            }

    asyncio.create_task(_execute())

    return {
        "run_id": run_id,
        "status": "running",
        "agent_type": "improvement",
        "message": "Improvement analysis started. Poll GET /autonomous/runs/{run_id} for results.",
    }


@router.get("/runs/{run_id}")
async def get_agent_run(
    run_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Get the status and results of an autonomous agent run."""
    run = _agent_runs.get(run_id)
    if not run or run.get("org_id") != str(user.org_id):
        return {"run_id": run_id, "status": "not_found"}
    return {"run_id": run_id, **{k: v for k, v in run.items() if k != "org_id"}}


@router.get("/runs")
async def list_agent_runs(
    user: CurrentUser = Depends(get_current_user),
    agent_type: str | None = None,
    status_filter: str | None = None,
) -> dict[str, Any]:
    """List recent autonomous agent runs."""
    org_str = str(user.org_id)
    runs = []
    for run_id, run_data in _agent_runs.items():
        if run_data.get("org_id") != org_str:
            continue
        if agent_type and run_data.get("agent_type") != agent_type:
            continue
        if status_filter and run_data.get("status") != status_filter:
            continue
        runs.append({
            "run_id": run_id,
            "status": run_data.get("status"),
            "agent_type": run_data.get("agent_type"),
        })
    return {"runs": runs[-50:], "total": len(runs)}
