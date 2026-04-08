"""Base verifier interface for the verdict mesh.

Every verifier produces an independently explainable result. The registry
runs all verifiers and aggregates results. A PR should only be blockable
when the failure is supported by enough independent evidence.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.services.simulation.types import SimulationResult


@dataclass
class VerifierContext:
    """Everything a verifier needs to produce a verdict.

    Pre-computed and shared across all verifiers in a single run
    to avoid redundant queries.
    """

    simulation_result: SimulationResult
    case_assertions: list[dict[str, Any]]
    org_id: UUID | None = None
    agent_id: UUID | None = None
    contract: Any | None = None
    baselines: Any | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerifierOutput:
    """Typed result from a single verifier.

    Each verifier produces exactly one output per test case execution.
    The verdict mesh aggregates these into a final pass/fail decision.
    """

    verifier_name: str
    verifier_version: str
    verdict: str  # "pass" | "fail" | "warn" | "error" | "skip"
    confidence: float  # 0.0 - 1.0
    severity: str  # "info" | "warning" | "error" | "critical"
    assertions: list[dict[str, Any]]
    duration_ms: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


class Verifier(ABC):
    """Base class for all verifiers in the verdict mesh.

    Each verifier is independent, stateless, and produces typed output.
    A crashed verifier returns an error output — it never breaks the pipeline.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        ...

    @abstractmethod
    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        ...
