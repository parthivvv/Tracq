"""Repository for RunPlans and RunPlanItems."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.run_plan import RunPlan, RunPlanItem, RunPlanStatus


class RunPlanRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        org_id: UUID,
        change_set_id: UUID,
        mode: str = "warn",
        affected_agent_ids: list | None = None,
        confidence: float = 0.0,
        blast_radius: str = "unknown",
        rationale: str = "",
    ) -> RunPlan:
        plan = RunPlan(
            org_id=org_id,
            change_set_id=change_set_id,
            mode=mode,
            affected_agent_ids=affected_agent_ids or [],
            confidence=confidence,
            blast_radius=blast_radius,
            rationale=rationale,
        )
        self.db.add(plan)
        await self.db.flush()
        return plan

    async def get(self, run_plan_id: UUID, org_id: UUID) -> RunPlan | None:
        result = await self.db.execute(
            select(RunPlan).where(
                RunPlan.id == run_plan_id,
                RunPlan.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_for_change_set(self, change_set_id: UUID) -> RunPlan | None:
        result = await self.db.execute(
            select(RunPlan)
            .where(RunPlan.change_set_id == change_set_id)
            .order_by(RunPlan.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def update_status(self, plan: RunPlan, status: RunPlanStatus) -> None:
        plan.status = status
        await self.db.flush()

    async def set_test_run_ids(self, plan: RunPlan, run_ids: list[str]) -> None:
        plan.test_run_ids = run_ids
        await self.db.flush()

    async def set_counts(self, plan: RunPlan, total_suites: int, total_cases: int) -> None:
        plan.total_suites = total_suites
        plan.total_cases = total_cases
        await self.db.flush()

    async def set_workflow_id(self, plan: RunPlan, workflow_id: str) -> None:
        plan.workflow_id = workflow_id
        await self.db.flush()

    # --- Items ---

    async def add_item(
        self,
        run_plan_id: UUID,
        suite_id: UUID,
        case_ids: list[str] | None = None,
        selection_reason: str = "",
        triggered_by_categories: list[str] | None = None,
        priority: str = "medium",
        agent_id: UUID | None = None,
    ) -> RunPlanItem:
        item = RunPlanItem(
            run_plan_id=run_plan_id,
            suite_id=suite_id,
            case_ids=case_ids or [],
            selection_reason=selection_reason,
            triggered_by_categories=triggered_by_categories or [],
            priority=priority,
            agent_id=agent_id,
        )
        self.db.add(item)
        await self.db.flush()
        return item

    async def get_items(self, run_plan_id: UUID) -> list[RunPlanItem]:
        from sqlalchemy import case

        # Correct priority ordering: high > medium > low
        priority_order = case(
            (RunPlanItem.priority == "high", 3),
            (RunPlanItem.priority == "medium", 2),
            (RunPlanItem.priority == "low", 1),
            else_=0,
        )
        result = await self.db.execute(
            select(RunPlanItem)
            .where(RunPlanItem.run_plan_id == run_plan_id)
            .order_by(priority_order.desc())
        )
        return list(result.scalars().all())
