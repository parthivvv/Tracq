from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent


class AgentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, org_id: UUID, name: str, description: str = "") -> Agent:
        agent = Agent(org_id=org_id, name=name, description=description)
        self.db.add(agent)
        await self.db.flush()
        return agent

    async def get_by_id(self, agent_id: UUID, org_id: UUID) -> Agent | None:
        result = await self.db.execute(
            select(Agent).where(
                Agent.id == agent_id,
                Agent.org_id == org_id,
                Agent.deleted_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: UUID) -> list[Agent]:
        result = await self.db.execute(
            select(Agent)
            .where(Agent.org_id == org_id, Agent.deleted_at.is_(None))
            .order_by(Agent.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_or_create(self, org_id: UUID, agent_id: UUID, name: str = "") -> Agent:
        agent = await self.get_by_id(agent_id, org_id)
        if agent:
            return agent
        # Agent might be auto-registered via trace ingestion
        agent = Agent(id=agent_id, org_id=org_id, name=name or f"agent-{str(agent_id)[:8]}")
        self.db.add(agent)
        await self.db.flush()
        return agent
