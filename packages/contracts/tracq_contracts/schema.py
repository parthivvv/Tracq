from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Permission(str, Enum):
    READ = "read"
    WRITE = "write"
    DELETE = "delete"
    EXECUTE = "execute"


class ToolSpec(BaseModel):
    name: str
    endpoint: str | None = None
    permissions: list[Permission] = Field(default_factory=list)
    rate_limit: str | None = None
    timeout_ms: int = 5000
    requires_approval: bool = False


class LLMSpec(BaseModel):
    providers: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    max_tokens_per_call: int = 4096
    max_calls_per_trace: int = 25


class BudgetSpec(BaseModel):
    max_cost_per_trace_usd: float = 1.0
    max_monthly_spend_usd: float = 10000.0
    alert_threshold_pct: int = 80


class SLOMetric(BaseModel):
    target: float
    variance_band: float = 0.0
    window: str = "7d"


class SLOSpec(BaseModel):
    success_rate: SLOMetric | None = None
    p95_latency_ms: SLOMetric | None = None
    cost_per_success_usd: SLOMetric | None = None


class RoutingPattern(str, Enum):
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    CONDITIONAL = "conditional"


class ForbiddenPattern(str, Enum):
    INFINITE_LOOP = "infinite_loop"
    UNBOUNDED_RECURSION = "unbounded_recursion"


class RoutingSpec(BaseModel):
    max_steps: int = 15
    max_parallel_tool_calls: int = 3
    allowed_patterns: list[RoutingPattern] = Field(
        default_factory=lambda: [RoutingPattern.SEQUENTIAL, RoutingPattern.PARALLEL]
    )
    forbidden_patterns: list[ForbiddenPattern] = Field(
        default_factory=lambda: [ForbiddenPattern.INFINITE_LOOP]
    )


class MemoryType(str, Enum):
    CONVERSATION = "conversation"
    PERSISTENT = "persistent"
    NONE = "none"


class MemorySpec(BaseModel):
    type: MemoryType = MemoryType.CONVERSATION
    max_context_tokens: int = 32000
    persistence: str = "session"


class AgentContract(BaseModel):
    version: str = "1.0"
    name: str
    description: str = ""
    tools: list[ToolSpec] = Field(default_factory=list)
    llm: LLMSpec = Field(default_factory=LLMSpec)
    budget: BudgetSpec = Field(default_factory=BudgetSpec)
    slos: SLOSpec = Field(default_factory=SLOSpec)
    routing: RoutingSpec = Field(default_factory=RoutingSpec)
    memory: MemorySpec = Field(default_factory=MemorySpec)

    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def has_write_permissions(self) -> bool:
        return any(
            Permission.WRITE in t.permissions or Permission.DELETE in t.permissions
            for t in self.tools
        )
