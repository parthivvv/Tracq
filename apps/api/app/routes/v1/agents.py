from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.agent_repo import AgentRepository
from app.schemas.agents import AgentCreate, AgentListResponse, AgentResponse

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/", status_code=status.HTTP_201_CREATED, response_model=AgentResponse)
async def create_agent(
    payload: AgentCreate,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> AgentResponse:
    repo = AgentRepository(db)
    agent = await repo.create(
        org_id=user.org_id,
        name=payload.name,
        description=payload.description,
    )
    return AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        status=agent.status,
        created_at=agent.created_at.isoformat(),
    )


@router.get("/", response_model=AgentListResponse)
async def list_agents(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentListResponse:
    repo = AgentRepository(db)
    agents = await repo.list_for_org(user.org_id)
    return AgentListResponse(
        items=[
            AgentResponse(
                id=a.id,
                name=a.name,
                description=a.description,
                status=a.status,
                created_at=a.created_at.isoformat(),
            )
            for a in agents
        ]
    )


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentResponse:
    repo = AgentRepository(db)
    agent = await repo.get_by_id(agent_id, user.org_id)
    if not agent:
        raise NotFoundError("Agent", str(agent_id))
    return AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        status=agent.status,
        created_at=agent.created_at.isoformat(),
    )
