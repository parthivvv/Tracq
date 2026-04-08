"""RunPlan read routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.models.run_plan import RunPlan, RunPlanItem

router = APIRouter(prefix="/run-plans", tags=["run-plans"])


@router.get("/{run_plan_id}")
async def get_run_plan(
    run_plan_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await db.execute(
        select(RunPlan).where(
            RunPlan.id == run_plan_id,
            RunPlan.org_id == user.org_id,
        )
    )
    plan = result.scalar_one_or_none()
    if not plan:
        raise NotFoundError("RunPlan", str(run_plan_id))

    # Load items with priority ordering
    priority_order = case(
        (RunPlanItem.priority == "high", 3),
        (RunPlanItem.priority == "medium", 2),
        (RunPlanItem.priority == "low", 1),
        else_=0,
    )
    items_result = await db.execute(
        select(RunPlanItem)
        .where(RunPlanItem.run_plan_id == plan.id)
        .order_by(priority_order.desc())
    )
    items = list(items_result.scalars().all())

    return {
        "id": str(plan.id),
        "org_id": str(plan.org_id),
        "change_set_id": str(plan.change_set_id),
        "mode": plan.mode,
        "status": plan.status.value if hasattr(plan.status, "value") else str(plan.status),
        "affected_agent_ids": plan.affected_agent_ids,
        "total_suites": plan.total_suites,
        "total_cases": plan.total_cases,
        "confidence": plan.confidence,
        "blast_radius": plan.blast_radius,
        "rationale": plan.rationale,
        "test_run_ids": plan.test_run_ids,
        "workflow_id": plan.workflow_id,
        "created_at": plan.created_at.isoformat() if plan.created_at else "",
        "items": [
            {
                "id": str(item.id),
                "suite_id": str(item.suite_id),
                "case_ids": item.case_ids,
                "selection_reason": item.selection_reason,
                "triggered_by_categories": item.triggered_by_categories,
                "priority": item.priority,
                "agent_id": str(item.agent_id) if item.agent_id else None,
            }
            for item in items
        ],
    }
