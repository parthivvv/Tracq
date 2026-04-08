from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SpanCreate(BaseModel):
    span_id: str
    parent_span_id: str = ""
    name: str
    kind: str = "internal"
    status: str = "ok"
    started_at: datetime
    ended_at: datetime
    attributes: dict = Field(default_factory=dict)
    events: list[dict] = Field(default_factory=list)


class ToolCallCreate(BaseModel):
    id: str
    span_id: str = ""
    tool_name: str
    tool_use_id: str = ""
    tool_schema_json: str = ""
    turn_index: int = 0
    input_data: dict = Field(default_factory=dict)
    output_data: dict = Field(default_factory=dict)
    status_code: int = 200
    error: str = ""
    latency_ms: int = 0
    cost_usd: float = 0.0
    started_at: datetime


class LLMCallCreate(BaseModel):
    id: str
    span_id: str = ""
    provider: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    started_at: datetime
    # Rich context fields for simulation
    messages_json: str = ""
    response_content_json: str = ""
    stop_reason: str = ""
    temperature: float | None = None
    max_tokens_setting: int | None = None
    thinking_mode: str = ""
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


class TraceCreate(BaseModel):
    trace_id: str
    agent_id: UUID
    name: str = ""
    status: str = "ok"
    started_at: datetime
    ended_at: datetime
    input_preview: str = ""
    output_preview: str = ""
    metadata: dict = Field(default_factory=dict)
    spans: list[SpanCreate] = Field(default_factory=list)
    tool_calls: list[ToolCallCreate] = Field(default_factory=list)
    llm_calls: list[LLMCallCreate] = Field(default_factory=list)
    # Rich context fields for simulation
    session_id: str = ""
    conversation_turn: int = 0
    agent_version: str = ""
    system_prompt: str = ""
    system_prompt_hash: str = ""
    tool_definitions: list[dict[str, Any]] = Field(default_factory=list)
    full_input: str = ""
    full_output: str = ""


class TraceBulkCreate(BaseModel):
    traces: list[TraceCreate] = Field(max_length=1000)


class TraceResponse(BaseModel):
    trace_id: str
    agent_id: UUID
    name: str
    status: str
    started_at: str
    ended_at: str
    duration_ms: int
    total_cost_usd: float
    total_tokens: int
    tool_call_count: int
    llm_call_count: int
    input_preview: str
    output_preview: str


class TraceListResponse(BaseModel):
    items: list[TraceResponse]
    cursor: str | None = None
    has_more: bool = False


class TraceDetailResponse(TraceResponse):
    spans: list[dict]
    tool_calls: list[dict]
    llm_calls: list[dict]
    metadata: dict
