"""Baseline verifier — statistical checks against production baselines.

Layer 2+3 of the verdict mesh. Uses pre-computed production baselines
to check cost, duration, completion, fault recovery, and decision consistency.
"""

from __future__ import annotations

from app.services.simulation.assertion_engine import AssertionResult, evaluate_simulation
from app.services.verifiers.base import Verifier, VerifierContext, VerifierOutput


class BaselineVerifier(Verifier):
    """Statistical baseline and simulation quality verifier.

    Wraps the existing evaluate_simulation() function which checks:
    - Completion
    - Fault recovery
    - Decision consistency
    - Cost bounded (when baselines provided)
    - Runtime errors
    - Output quality
    """

    @property
    def name(self) -> str:
        return "baseline"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        assertions: list[AssertionResult] = evaluate_simulation(
            ctx.simulation_result,
            ctx.baselines,
        )

        assertion_dicts = [
            {
                "name": a.name,
                "passed": a.passed,
                "description": a.description,
                "expected": a.expected,
                "actual": a.actual,
                "severity": a.severity,
            }
            for a in assertions
        ]

        has_error = any(
            not a.passed and a.severity in ("error", "critical")
            for a in assertions
        )
        has_warning = any(
            not a.passed and a.severity == "warning"
            for a in assertions
        )

        if has_error:
            verdict = "fail"
            severity = "error"
        elif has_warning:
            verdict = "warn"
            severity = "warning"
        else:
            verdict = "pass"
            severity = "info"

        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict=verdict,
            confidence=1.0,
            severity=severity,
            assertions=assertion_dicts,
        )
