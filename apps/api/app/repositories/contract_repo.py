from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contract import AgentContract, ContractStatus


class ContractRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        org_id: UUID,
        agent_id: UUID,
        yaml_content: str,
        parsed: dict,
        inferred_from_traces: int = 0,
        status: ContractStatus = ContractStatus.DRAFT,
        parent_version_id: UUID | None = None,
        change_summary: str = "",
    ) -> AgentContract:
        version = await self._next_version(org_id, agent_id)
        contract = AgentContract(
            org_id=org_id,
            agent_id=agent_id,
            version=version,
            status=status,
            yaml_content=yaml_content,
            parsed=parsed,
            inferred_from_traces=inferred_from_traces,
            parent_version_id=parent_version_id,
            change_summary=change_summary,
        )
        self.db.add(contract)
        await self.db.flush()
        return contract

    async def get_by_id(self, contract_id: UUID, org_id: UUID) -> AgentContract | None:
        result = await self.db.execute(
            select(AgentContract).where(
                AgentContract.id == contract_id,
                AgentContract.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_latest_for_agent(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> AgentContract | None:
        result = await self.db.execute(
            select(AgentContract)
            .where(
                AgentContract.org_id == org_id,
                AgentContract.agent_id == agent_id,
            )
            .order_by(AgentContract.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_enforced_for_agent(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> AgentContract | None:
        result = await self.db.execute(
            select(AgentContract)
            .where(
                AgentContract.org_id == org_id,
                AgentContract.agent_id == agent_id,
                AgentContract.status == ContractStatus.ENFORCED,
            )
            .order_by(AgentContract.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: UUID) -> list[AgentContract]:
        result = await self.db.execute(
            select(AgentContract)
            .where(AgentContract.org_id == org_id)
            .order_by(AgentContract.created_at.desc())
        )
        return list(result.scalars().all())

    async def list_versions(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> list[AgentContract]:
        result = await self.db.execute(
            select(AgentContract)
            .where(
                AgentContract.org_id == org_id,
                AgentContract.agent_id == agent_id,
            )
            .order_by(AgentContract.version.desc())
        )
        return list(result.scalars().all())

    async def update_status(
        self,
        contract: AgentContract,
        status: ContractStatus,
    ) -> AgentContract:
        contract.status = status
        await self.db.flush()
        return contract

    async def _next_version(self, org_id: UUID, agent_id: UUID) -> int:
        result = await self.db.execute(
            select(func.coalesce(func.max(AgentContract.version), 0)).where(
                AgentContract.org_id == org_id,
                AgentContract.agent_id == agent_id,
            )
        )
        current_max = result.scalar_one()
        return current_max + 1
