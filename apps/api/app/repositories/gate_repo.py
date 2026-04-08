"""Repository for GateDecisions."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.gate_decision import GateDecision, GateVerdict


class GateRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        org_id: UUID,
        change_set_id: UUID,
        run_plan_id: UUID | None,
        decision: GateVerdict,
        confidence: float = 0.0,
        rationale: str = "",
        contract_impact: dict | None = None,
        regression_summary: dict | None = None,
        economic_impact: dict | None = None,
        report_markdown: str = "",
    ) -> GateDecision:
        gd = GateDecision(
            org_id=org_id,
            change_set_id=change_set_id,
            run_plan_id=run_plan_id,
            decision=decision,
            confidence=confidence,
            rationale=rationale,
            contract_impact=contract_impact or {},
            regression_summary=regression_summary or {},
            economic_impact=economic_impact or {},
            report_markdown=report_markdown,
        )
        self.db.add(gd)
        await self.db.flush()
        return gd

    async def get(self, gate_id: UUID, org_id: UUID) -> GateDecision | None:
        result = await self.db.execute(
            select(GateDecision).where(
                GateDecision.id == gate_id,
                GateDecision.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_for_change_set(self, change_set_id: UUID) -> GateDecision | None:
        result = await self.db.execute(
            select(GateDecision)
            .where(GateDecision.change_set_id == change_set_id)
            .order_by(GateDecision.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: UUID, limit: int = 50) -> list[GateDecision]:
        result = await self.db.execute(
            select(GateDecision)
            .where(GateDecision.org_id == org_id)
            .order_by(GateDecision.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def set_check_run(
        self,
        gd: GateDecision,
        check_run_id: int,
        check_run_status: str,
    ) -> None:
        gd.check_run_id = check_run_id
        gd.check_run_status = check_run_status
        await self.db.flush()
