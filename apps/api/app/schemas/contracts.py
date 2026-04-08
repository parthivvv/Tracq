from __future__ import annotations

from pydantic import BaseModel, Field


class ContractResponse(BaseModel):
    id: str
    agent_id: str
    version: int
    status: str
    yaml_content: str
    parsed: dict
    inferred_from_traces: int
    change_summary: str
    created_at: str


class ContractListResponse(BaseModel):
    items: list[ContractResponse]


class ContractUpdateRequest(BaseModel):
    yaml_content: str = Field(min_length=1)


class ContractDiffResponse(BaseModel):
    old_version: int | None = None
    new_version: int | None = None
    diffs: list[dict]
    message: str | None = None
