from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    org_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=255)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: UUID
    org_id: UUID


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(default_factory=lambda: ["trace:write"])


class ApiKeyCreateResponse(BaseModel):
    id: UUID
    name: str
    key: str  # Only returned once on creation
    created_at: str


class ApiKeyListItem(BaseModel):
    id: UUID
    name: str
    last_used_at: str | None
    created_at: str


class ApiKeyListResponse(BaseModel):
    items: list[ApiKeyListItem]
