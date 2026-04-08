from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, get_current_user
from app.services.world_model import (
    query_agent_behavior,
    query_failure_patterns,
    query_tool_knowledge,
)

router = APIRouter(prefix="/world-model", tags=["world-model"])


@router.get("/tools/{agent_id}/{tool_name}")
async def get_tool_knowledge(
    agent_id: UUID,
    tool_name: str,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Query the World Model for knowledge about a specific tool."""
    results = await query_tool_knowledge(user.org_id, agent_id, tool_name)
    return {"tool_name": tool_name, "knowledge": results}


@router.get("/failures/{agent_id}")
async def get_failure_patterns(
    agent_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Query the World Model for failure patterns across all tools."""
    results = await query_failure_patterns(user.org_id, agent_id)
    return {"agent_id": str(agent_id), "failure_patterns": results}


@router.get("/query/{agent_id}")
async def query_world_model(
    agent_id: UUID,
    q: str,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """General-purpose query against the Agent World Model."""
    results = await query_agent_behavior(user.org_id, agent_id, q)
    return {"query": q, "results": results}
