from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class OrgResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    plan: str
    created_at: str


class OrgUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)


class MemberResponse(BaseModel):
    user_id: UUID
    email: str
    name: str | None
    role: str


class MemberListResponse(BaseModel):
    items: list[MemberResponse]
