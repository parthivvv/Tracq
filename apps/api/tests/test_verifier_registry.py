"""Verifier registry tests.

Tests the pluggable verdict mesh:
- Registry runs all verifiers independently
- Crashed verifiers produce error output, not exceptions
- Each verifier produces typed output
- Critical severity is treated as blocking
"""

from __future__ import annotations

from app.services.simulation.assertion_engine import AssertionResult
from app.services.simulation.types import SimulationResult, SimulationStep
from app.services.verifiers.base import Verifier, VerifierContext, VerifierOutput
from app.services.verifiers.registry import VerifierRegistry


def _make_sim_result(
    completed: bool = True,
    final_output: str = "test output",
    cost: float = 0.01,
    steps: list | None = None,
    faults_injected: int = 0,
    faults_handled: int = 0,
    faults_caused_failure: int = 0,
    decision_match_rate: float = 1.0,
    error: str = "",
) -> SimulationResult:
    return SimulationResult(
        steps=steps or [],
        completed=completed,
        final_output=final_output,
        expected_output="expected test output",
        total_cost_usd=cost,
        total_duration_ms=1000,
        total_prompt_tokens=100,
        total_completion_tokens=50,
        faults_injected=faults_injected,
        faults_handled=faults_handled,
        faults_caused_failure=faults_caused_failure,
        decision_match_rate=decision_match_rate,
        error=error,
    )


class PassVerifier(Verifier):
    @property
    def name(self) -> str:
        return "always_pass"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict="pass",
            confidence=1.0,
            severity="info",
            assertions=[{"name": "pass_check", "passed": True, "description": "Always passes",
                         "expected": "", "actual": "", "severity": "info"}],
        )


class FailVerifier(Verifier):
    @property
    def name(self) -> str:
        return "always_fail"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict="fail",
            confidence=1.0,
            severity="error",
            assertions=[{"name": "fail_check", "passed": False, "description": "Always fails",
                         "expected": "pass", "actual": "fail", "severity": "error"}],
        )


class CrashVerifier(Verifier):
    @property
    def name(self) -> str:
        return "crashes"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        raise RuntimeError("Verifier crashed!")


class CriticalVerifier(Verifier):
    @property
    def name(self) -> str:
        return "critical_fail"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict="fail",
            confidence=1.0,
            severity="critical",
            assertions=[{"name": "critical_check", "passed": False,
                         "description": "Critical violation",
                         "expected": "compliant", "actual": "violated",
                         "severity": "critical"}],
        )


def test_registry_runs_all_verifiers():
    registry = VerifierRegistry()
    registry.register(PassVerifier())
    registry.register(FailVerifier())

    ctx = VerifierContext(simulation_result=_make_sim_result(), case_assertions=[])
    results = registry.run_all(ctx)

    assert len(results) == 2
    assert results[0].verifier_name == "always_pass"
    assert results[0].verdict == "pass"
    assert results[1].verifier_name == "always_fail"
    assert results[1].verdict == "fail"


def test_crashed_verifier_returns_error_output():
    registry = VerifierRegistry()
    registry.register(PassVerifier())
    registry.register(CrashVerifier())
    registry.register(FailVerifier())

    ctx = VerifierContext(simulation_result=_make_sim_result(), case_assertions=[])
    results = registry.run_all(ctx)

    assert len(results) == 3
    assert results[0].verdict == "pass"
    assert results[1].verdict == "error"  # crashed verifier
    assert results[1].verifier_name == "crashes"
    assert results[2].verdict == "fail"


def test_empty_registry():
    registry = VerifierRegistry()
    ctx = VerifierContext(simulation_result=_make_sim_result(), case_assertions=[])
    results = registry.run_all(ctx)
    assert len(results) == 0


def test_verifier_count():
    registry = VerifierRegistry()
    assert registry.verifier_count == 0
    registry.register(PassVerifier())
    assert registry.verifier_count == 1
    registry.register(FailVerifier())
    assert registry.verifier_count == 2


def test_critical_severity_in_assertions():
    """Critical severity from a verifier should be present in output."""
    registry = VerifierRegistry()
    registry.register(CriticalVerifier())

    ctx = VerifierContext(simulation_result=_make_sim_result(), case_assertions=[])
    results = registry.run_all(ctx)

    assert len(results) == 1
    assert results[0].severity == "critical"
    assert results[0].assertions[0]["severity"] == "critical"
    assert results[0].assertions[0]["passed"] is False


def test_default_registry_has_three_verifiers():
    from app.services.verifiers.default_registry import build_default_registry

    registry = build_default_registry()
    assert registry.verifier_count == 3


def test_baseline_verifier_without_baselines():
    """Baseline verifier should work even without baselines."""
    from app.services.verifiers.baseline_verifier import BaselineVerifier

    verifier = BaselineVerifier()
    ctx = VerifierContext(
        simulation_result=_make_sim_result(),
        case_assertions=[],
        baselines=None,
    )
    output = verifier.verify(ctx)
    assert output.verdict in ("pass", "warn", "fail")
    assert len(output.assertions) > 0


def test_contract_verifier_skips_without_contract():
    """Contract verifier should skip when no contract is provided."""
    from app.services.verifiers.contract_verifier import ContractVerifier

    verifier = ContractVerifier()
    ctx = VerifierContext(
        simulation_result=_make_sim_result(),
        case_assertions=[],
        contract=None,
    )
    output = verifier.verify(ctx)
    assert output.verdict == "skip"


def test_case_assertion_verifier_handles_all_types():
    """Case assertion verifier handles status, max_cost, max_steps, tool_sequence, no_tool_errors."""
    from app.services.verifiers.case_assertion_verifier import CaseAssertionVerifier

    verifier = CaseAssertionVerifier()
    ctx = VerifierContext(
        simulation_result=_make_sim_result(),
        case_assertions=[
            {"type": "status", "expected": "ok"},
            {"type": "max_cost", "max_usd": 1.0},
            {"type": "max_steps", "max": 50},
            {"type": "max_duration", "max_ms": 5000},
            {"type": "no_tool_errors"},
        ],
    )
    output = verifier.verify(ctx)
    assert len(output.assertions) == 5
    # All should pass given the defaults in _make_sim_result
    for a in output.assertions:
        assert a["passed"] is True, f"{a['name']} failed: {a}"


def test_case_assertion_verifier_status_mismatch():
    """Case assertion verifier catches status mismatch."""
    from app.services.verifiers.case_assertion_verifier import CaseAssertionVerifier

    verifier = CaseAssertionVerifier()
    ctx = VerifierContext(
        simulation_result=_make_sim_result(completed=False, error="failed"),
        case_assertions=[{"type": "status", "expected": "ok"}],
    )
    output = verifier.verify(ctx)
    assert output.verdict == "fail"
    assert output.assertions[0]["passed"] is False


def test_case_assertion_verifier_cost_exceeded():
    """Case assertion verifier catches cost overrun."""
    from app.services.verifiers.case_assertion_verifier import CaseAssertionVerifier

    verifier = CaseAssertionVerifier()
    ctx = VerifierContext(
        simulation_result=_make_sim_result(cost=5.0),
        case_assertions=[{"type": "max_cost", "max_usd": 1.0}],
    )
    output = verifier.verify(ctx)
    assert output.assertions[0]["passed"] is False
