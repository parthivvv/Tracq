from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class FaultType(str, Enum):
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    SLOW_RESPONSE = "slow_response"
    WRONG_DATA = "wrong_data"
    MISSING_FIELDS = "missing_fields"
    STALE_DATA = "stale_data"
    SCHEMA_DRIFT = "schema_drift"
    EMPTY_RESPONSE = "empty_response"
    TYPE_MISMATCH = "type_mismatch"
    PARTIAL_FAILURE = "partial_failure"
    PERMISSION_DENIED = "permission_denied"
    SERVER_ERROR = "server_error"


@dataclass
class SimulationConfig:
    provider: str  # "anthropic" or "gemini"
    model: str
    api_key: str
    max_steps: int = 25
    timeout_per_step_s: float = 30.0
    temperature: float = 0.0  # Deterministic by default


@dataclass
class AgentContext:
    system_prompt: str
    tool_definitions: list[dict[str, Any]]
    initial_user_message: str
    expected_trajectory: list[dict[str, Any]]  # Captured tool call sequence
    expected_final_output: str = ""


@dataclass
class FaultSpec:
    step: int
    fault_type: FaultType
    parameters: dict[str, Any] = field(default_factory=dict)
    tool_name: str | None = None


@dataclass
class SimulationStep:
    step: int
    action: str  # "tool_use" or "text"
    tool_name: str | None = None
    tool_input: dict[str, Any] = field(default_factory=dict)
    tool_output: dict[str, Any] = field(default_factory=dict)
    tool_status_code: int = 200
    was_faulted: bool = False
    fault_type: str | None = None
    llm_text: str = ""
    expected_tool_name: str | None = None
    decision_matches: bool = True
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class SimulationResult:
    steps: list[SimulationStep]
    completed: bool
    final_output: str
    expected_output: str
    total_cost_usd: float = 0.0
    total_duration_ms: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    faults_injected: int = 0
    faults_handled: int = 0
    faults_caused_failure: int = 0
    decision_match_rate: float = 1.0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "completed": self.completed,
            "final_output": self.final_output,
            "expected_output": self.expected_output,
            "total_cost_usd": self.total_cost_usd,
            "total_duration_ms": self.total_duration_ms,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "faults_injected": self.faults_injected,
            "faults_handled": self.faults_handled,
            "faults_caused_failure": self.faults_caused_failure,
            "decision_match_rate": self.decision_match_rate,
            "error": self.error,
            "steps": [
                {
                    "step": s.step,
                    "action": s.action,
                    "tool_name": s.tool_name,
                    "tool_input": s.tool_input,
                    "tool_status_code": s.tool_status_code,
                    "was_faulted": s.was_faulted,
                    "fault_type": s.fault_type,
                    "expected_tool_name": s.expected_tool_name,
                    "decision_matches": s.decision_matches,
                    "latency_ms": s.latency_ms,
                    "cost_usd": s.cost_usd,
                }
                for s in self.steps
            ],
        }
