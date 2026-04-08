"""Repository for ProactiveScenarioBatch and ProactiveScenario."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proactive_scenario import (
    ProactiveScenario,
    ProactiveScenarioBatch,
    ScenarioStatus,
)


class ProactiveScenarioRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # --- Batches ---

    async def create_batch(
        self,
        org_id: UUID,
        agent_id: UUID,
        change_set_id: UUID | None = None,
        generation_mode: str = "full",
        summary: str = "",
    ) -> ProactiveScenarioBatch:
        batch = ProactiveScenarioBatch(
            org_id=org_id,
            agent_id=agent_id,
            change_set_id=change_set_id,
            generation_mode=generation_mode,
            summary=summary,
        )
        self.db.add(batch)
        await self.db.flush()
        return batch

    async def get_batch(self, batch_id: UUID, org_id: UUID) -> ProactiveScenarioBatch | None:
        result = await self.db.execute(
            select(ProactiveScenarioBatch).where(
                ProactiveScenarioBatch.id == batch_id,
                ProactiveScenarioBatch.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_batches(
        self,
        org_id: UUID,
        agent_id: UUID | None = None,
        limit: int = 50,
    ) -> list[ProactiveScenarioBatch]:
        q = select(ProactiveScenarioBatch).where(
            ProactiveScenarioBatch.org_id == org_id,
        )
        if agent_id:
            q = q.where(ProactiveScenarioBatch.agent_id == agent_id)
        q = q.order_by(ProactiveScenarioBatch.created_at.desc()).limit(limit)
        result = await self.db.execute(q)
        return list(result.scalars().all())

    async def set_batch_count(self, batch: ProactiveScenarioBatch, count: int) -> None:
        batch.total_scenarios = count
        await self.db.flush()

    # --- Scenarios ---

    async def create_scenario(
        self,
        batch_id: UUID,
        org_id: UUID,
        agent_id: UUID,
        title: str,
        description: str,
        priority: str,
        risk_score: float,
        source_types: list[str],
        rationale: str,
        evidence_refs: dict,
        draft_case: dict,
        baseline_trace_ids: list[str] | None = None,
        change_set_id: UUID | None = None,
    ) -> ProactiveScenario:
        scenario = ProactiveScenario(
            batch_id=batch_id,
            org_id=org_id,
            agent_id=agent_id,
            change_set_id=change_set_id,
            title=title,
            description=description,
            priority=priority,
            risk_score=risk_score,
            source_types=source_types,
            rationale=rationale,
            evidence_refs=evidence_refs,
            draft_case=draft_case,
            baseline_trace_ids=baseline_trace_ids or [],
        )
        self.db.add(scenario)
        await self.db.flush()
        return scenario

    async def get_scenario(self, scenario_id: UUID, org_id: UUID) -> ProactiveScenario | None:
        result = await self.db.execute(
            select(ProactiveScenario).where(
                ProactiveScenario.id == scenario_id,
                ProactiveScenario.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_scenarios_for_batch(
        self,
        batch_id: UUID,
        org_id: UUID,
    ) -> list[ProactiveScenario]:
        result = await self.db.execute(
            select(ProactiveScenario).where(
                ProactiveScenario.batch_id == batch_id,
                ProactiveScenario.org_id == org_id,
            ).order_by(ProactiveScenario.risk_score.desc())
        )
        return list(result.scalars().all())

    async def list_scenarios_for_agent(
        self,
        org_id: UUID,
        agent_id: UUID,
        limit: int = 50,
    ) -> list[ProactiveScenario]:
        result = await self.db.execute(
            select(ProactiveScenario).where(
                ProactiveScenario.org_id == org_id,
                ProactiveScenario.agent_id == agent_id,
            ).order_by(ProactiveScenario.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def update_status(
        self,
        scenario: ProactiveScenario,
        status: ScenarioStatus,
    ) -> None:
        scenario.status = status
        await self.db.flush()

    async def set_materialized(
        self,
        scenario: ProactiveScenario,
        case_id: UUID,
    ) -> None:
        scenario.materialized_case_id = case_id
        scenario.status = ScenarioStatus.MATERIALIZED
        await self.db.flush()

    async def set_last_run(
        self,
        scenario: ProactiveScenario,
        run_id: UUID,
    ) -> None:
        scenario.last_run_id = run_id
        scenario.status = ScenarioStatus.RUN
        await self.db.flush()
