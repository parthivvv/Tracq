"""Types mirroring the Tracq API trace schemas."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

try:
    from datetime import UTC
except ImportError:  # Python < 3.11
    UTC = timezone.utc
from uuid import UUID, uuid4, uuid5

TRACQ_NAMESPACE = UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")


def agent_id_from_name(name: str) -> UUID:
    """Deterministic agent ID from agent name."""
    return uuid5(TRACQ_NAMESPACE, name)


def _now() -> datetime:
    return datetime.now(UTC)


def _uid() -> str:
    return str(uuid4())


@dataclass
class ToolCallRecord:
    tool_name: str
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: dict[str, Any] = field(default_factory=dict)
    status_code: int = 200
    error: str = ""
    cost_usd: float = 0.0
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None
    id: str = field(default_factory=_uid)
    tool_use_id: str = ""
    tool_schema: dict[str, Any] | None = None
    turn_index: int = 0

    @property
    def latency_ms(self) -> int:
        if self.ended_at and self.started_at:
            return int((self.ended_at - self.started_at).total_seconds() * 1000)
        return 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool_name": self.tool_name,
            "tool_use_id": self.tool_use_id,
            "tool_schema_json": json.dumps(self.tool_schema) if self.tool_schema else "",
            "turn_index": self.turn_index,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "status_code": self.status_code,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "cost_usd": self.cost_usd,
            "started_at": self.started_at.isoformat(),
        }


@dataclass
class LLMCallRecord:
    model: str
    provider: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None
    id: str = field(default_factory=_uid)
    # Rich context for simulation
    messages: list[dict[str, Any]] | None = None
    response_content: list[dict[str, Any]] | None = None
    stop_reason: str = ""
    temperature: float | None = None
    max_tokens_setting: int | None = None
    thinking_mode: str = ""
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0

    @property
    def latency_ms(self) -> int:
        if self.ended_at and self.started_at:
            return int((self.ended_at - self.started_at).total_seconds() * 1000)
        return 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "latency_ms": self.latency_ms,
            "started_at": self.started_at.isoformat(),
            "messages_json": json.dumps(self.messages) if self.messages else "",
            "response_content_json": (
                json.dumps(self.response_content) if self.response_content else ""
            ),
            "stop_reason": self.stop_reason,
            "temperature": self.temperature,
            "max_tokens_setting": self.max_tokens_setting,
            "thinking_mode": self.thinking_mode,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_creation_tokens": self.cache_creation_tokens,
        }


@dataclass
class TraceRecord:
    agent_name: str
    trace_id: str = field(default_factory=_uid)
    name: str = ""
    input_preview: str = ""
    output_preview: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    llm_calls: list[LLMCallRecord] = field(default_factory=list)
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None
    status: str = "ok"
    # Rich context for simulation
    system_prompt: str = ""
    tool_definitions: list[dict[str, Any]] = field(default_factory=list)
    session_id: str = ""
    conversation_turn: int = 0
    agent_version: str = ""
    full_input: str = ""
    full_output: str = ""

    @property
    def agent_id(self) -> str:
        return str(agent_id_from_name(self.agent_name))

    @property
    def system_prompt_hash(self) -> str:
        if not self.system_prompt:
            return ""
        return hashlib.sha256(self.system_prompt.encode()).hexdigest()[:16]

    def to_payload(self) -> dict[str, Any]:
        ended = self.ended_at or _now()
        return {
            "trace_id": self.trace_id,
            "agent_id": self.agent_id,
            "name": self.name or self.agent_name,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "ended_at": ended.isoformat(),
            "input_preview": self.input_preview[:500],
            "output_preview": self.output_preview[:500],
            "metadata": self.metadata,
            "tool_calls": [tc.to_dict() for tc in self.tool_calls],
            "llm_calls": [lc.to_dict() for lc in self.llm_calls],
            # Rich context
            "session_id": self.session_id,
            "conversation_turn": self.conversation_turn,
            "agent_version": self.agent_version,
            "system_prompt": self.system_prompt,
            "system_prompt_hash": self.system_prompt_hash,
            "tool_definitions": self.tool_definitions,
            "full_input": self.full_input,
            "full_output": self.full_output,
        }
