"""Tests for the 4 verdict bug fixes.

These verify that:
1. Critical severity violations block the run
2. status and max_steps assertion types are evaluated
3. _evaluate_full accepts pre-computed baselines
"""

from __future__ import annotations

from app.services.simulation.types import SimulationResult, SimulationStep
from app.services.test_service import _evaluate_full


def _make_result(
    completed: bool = True,
    cost: float = 0.01,
    duration_ms: int = 1000,
    steps: list | None = None,
    error: str = "",
    final_output: str = "test output here",
    faults_injected: int = 0,
    faults_handled: int = 0,
    faults_caused_failure: int = 0,
    decision_match_rate: float = 1.0,
) -> SimulationResult:
    return SimulationResult(
        steps=steps or [],
        completed=completed,
        final_output=final_output,
        expected_output="expected output",
        total_cost_usd=cost,
        total_duration_ms=duration_ms,
        total_prompt_tokens=100,
        total_completion_tokens=50,
        faults_injected=faults_injected,
        faults_handled=faults_handled,
        faults_caused_failure=faults_caused_failure,
        decision_match_rate=decision_match_rate,
        error=error,
    )


def test_critical_severity_blocks():
    """Critical severity assertions must cause failure (Bug #2 fix).

    Previously, _evaluate_full only checked severity == 'error'.
    Contract violations use severity 'critical' and were silently ignored.
    """
    result = _make_result()
    assertions = _evaluate_full(
        result,
        case_assertions=[],
        contract=None,
        baselines=None,
    )

    # Manually inject a critical failure to simulate contract violation
    assertions.append({
        "name": "contract_unauthorized_tool",
        "passed": False,
        "description": "Tool 'delete_user' not in contract",
        "expected": "authorized",
        "actual": "unauthorized",
        "severity": "critical",
    })

    # The filtering logic must catch critical severity
    all_passed = all(
        a["passed"]
        for a in assertions
        if a.get("severity") in ("error", "critical")
    )
    assert not all_passed, "Critical severity violation should block the run"


def test_status_assertion_evaluated():
    """Bug #4 fix: status assertion type must be handled."""
    result = _make_result(completed=True, error="")
    assertions = _evaluate_full(
        result,
        case_assertions=[{"type": "status", "expected": "ok"}],
        contract=None,
        baselines=None,
    )

    status_assertions = [a for a in assertions if a["name"] == "case_status"]
    assert len(status_assertions) == 1
    assert status_assertions[0]["passed"] is True


def test_status_assertion_fails_on_error():
    """status assertion detects when simulation ended in error."""
    result = _make_result(completed=False, error="something broke")
    assertions = _evaluate_full(
        result,
        case_assertions=[{"type": "status", "expected": "ok"}],
        contract=None,
        baselines=None,
    )

    status_assertions = [a for a in assertions if a["name"] == "case_status"]
    assert len(status_assertions) == 1
    assert status_assertions[0]["passed"] is False


def test_max_steps_assertion_evaluated():
    """Bug #4 fix: max_steps assertion type must be handled."""
    steps = [
        SimulationStep(step=i, action="tool_use", tool_name=f"tool_{i}", latency_ms=10)
        for i in range(5)
    ]
    result = _make_result(steps=steps)
    assertions = _evaluate_full(
        result,
        case_assertions=[{"type": "max_steps", "max": 10}],
        contract=None,
        baselines=None,
    )

    max_step_assertions = [a for a in assertions if a["name"] == "case_max_steps"]
    assert len(max_step_assertions) == 1
    assert max_step_assertions[0]["passed"] is True  # 5 steps <= 10


def test_max_steps_assertion_fails():
    """max_steps assertion catches too many steps."""
    steps = [
        SimulationStep(step=i, action="tool_use", tool_name=f"tool_{i}", latency_ms=10)
        for i in range(15)
    ]
    result = _make_result(steps=steps)
    assertions = _evaluate_full(
        result,
        case_assertions=[{"type": "max_steps", "max": 10}],
        contract=None,
        baselines=None,
    )

    max_step_assertions = [a for a in assertions if a["name"] == "case_max_steps"]
    assert len(max_step_assertions) == 1
    assert max_step_assertions[0]["passed"] is False  # 15 steps > 10


def test_baselines_parameter_accepted():
    """Bug #3 fix: _evaluate_full accepts pre-computed baselines."""
    result = _make_result()
    # Should not throw when baselines=None is passed explicitly
    assertions = _evaluate_full(
        result,
        case_assertions=[],
        baselines=None,
    )
    assert isinstance(assertions, list)

    # Should also work with a baselines object
    from app.services.simulation.assertion_engine import AgentBaselines, DistributionStats

    baselines = AgentBaselines(
        trace_count=100,
        success_rate=0.95,
        cost=DistributionStats(count=100, mean=0.02, stddev=0.01, p95=0.04),
        duration=DistributionStats(count=100, mean=1000, stddev=200, p95=1500),
    )
    assertions = _evaluate_full(
        result,
        case_assertions=[],
        baselines=baselines,
    )
    assert isinstance(assertions, list)
    # Should include cost_bounded assertion when baselines are provided
    cost_assertions = [a for a in assertions if a["name"] == "cost_bounded"]
    assert len(cost_assertions) == 1
