from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = ""


class AgentResponse(BaseModel):
    id: UUID
    name: str
    description: str
    status: str
    created_at: str


class AgentListResponse(BaseModel):
    items: list[AgentResponse]
