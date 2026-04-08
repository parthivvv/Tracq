"""Tests for the gate engine — deterministic gate decisions."""

from __future__ import annotations

from app.services.change_intelligence.gate_engine import (
    GateDecisionDraft,
    RunResultSummary,
    build_gate_decision,
)


def _summary(top_categories: list[str], has_unknown: bool = False) -> dict:
    return {
        "total_files": 3,
        "top_categories": top_categories,
        "has_unknown": has_unknown,
        "category_counts": {c: 1 for c in top_categories},
        "avg_confidence": 0.8,
    }


def _plan(agents: list[str] = None, suites: int = 1, cases: int = 5) -> dict:
    return {
        "affected_agent_ids": agents or ["agent-1"],
        "total_suites": suites,
        "total_cases": cases,
        "blast_radius": "narrow",
        "confidence": 0.8,
        "mode": "warn",
    }


def _results(passed: int = 0, failed: int = 0, errored: int = 0) -> RunResultSummary:
    details = []
    for i in range(passed):
        details.append({"run_id": f"r-p-{i}", "suite_id": f"s-{i}", "status": "passed"})
    for i in range(failed):
        details.append({"run_id": f"r-f-{i}", "suite_id": f"s-f-{i}", "status": "failed"})
    for i in range(errored):
        details.append({"run_id": f"r-e-{i}", "suite_id": f"s-e-{i}", "status": "error"})
    return RunResultSummary(
        total_runs=passed + failed + errored,
        passed_runs=passed, failed_runs=failed, error_runs=errored,
        run_details=details,
    )


class TestPassDecision:
    def test_all_pass_no_warn_categories(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(suites=2), _results(passed=2),
        )
        assert draft.decision == "pass"

    def test_pass_confidence_raised_with_multiple_passing(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(suites=3), _results(passed=3),
        )
        assert draft.confidence > 0.8


class TestWarnDecision:
    def test_failed_run_triggers_warn(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(), _results(passed=1, failed=1),
        )
        assert draft.decision == "warn"
        assert "failed" in draft.rationale.lower()

    def test_errored_run_triggers_warn(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(), _results(passed=1, errored=1),
        )
        assert draft.decision == "warn"

    def test_contract_change_triggers_warn_even_if_all_pass(self):
        draft = build_gate_decision(
            _summary(["contract_change"]),
            _plan(), _results(passed=2),
        )
        assert draft.decision == "warn"
        assert "contract_change" in draft.rationale

    def test_tool_schema_change_triggers_warn(self):
        draft = build_gate_decision(
            _summary(["tool_schema_change"]),
            _plan(), _results(passed=1),
        )
        assert draft.decision == "warn"

    def test_budget_economic_change_triggers_warn(self):
        draft = build_gate_decision(
            _summary(["budget_economic_change"]),
            _plan(), _results(passed=1),
        )
        assert draft.decision == "warn"


class TestManualReviewDecision:
    def test_zero_suites_with_unknown_category(self):
        draft = build_gate_decision(
            _summary(["unknown"], has_unknown=True),
            _plan(suites=0, cases=0), _results(),
        )
        assert draft.decision == "manual_review"

    def test_zero_suites_with_runtime_dependency(self):
        draft = build_gate_decision(
            _summary(["runtime_dependency_change"]),
            _plan(suites=0, cases=0), _results(),
        )
        assert draft.decision == "manual_review"

    def test_affected_agents_with_no_suites(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(agents=["a-1"], suites=0, cases=0), _results(),
        )
        assert draft.decision == "manual_review"

    def test_manual_review_has_low_confidence(self):
        draft = build_gate_decision(
            _summary(["unknown"], has_unknown=True),
            _plan(suites=0), _results(),
        )
        assert draft.confidence <= 0.5


class TestErrorDecision:
    def test_explicit_execution_error(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(), _results(),
            execution_error="Pipeline crashed",
        )
        assert draft.decision == "error"
        assert "Pipeline crashed" in draft.rationale


class TestStructuredImpact:
    def test_contract_impact_detected(self):
        draft = build_gate_decision(
            _summary(["contract_change", "prompt_change"]),
            _plan(), _results(passed=1),
        )
        assert draft.contract_impact["detected"] is True
        assert "contract_change" in draft.contract_impact["categories"]
        assert draft.contract_impact["precise_diff_available"] is False

    def test_contract_impact_not_detected(self):
        draft = build_gate_decision(
            _summary(["model_provider_change"]),
            _plan(), _results(passed=1),
        )
        assert draft.contract_impact["detected"] is False

    def test_economic_impact_no_fake_projection(self):
        draft = build_gate_decision(
            _summary(["budget_economic_change"]),
            _plan(), _results(passed=1),
        )
        assert draft.economic_impact["detected"] is True
        assert draft.economic_impact["projection_available"] is False

    def test_regression_summary_structure(self):
        draft = build_gate_decision(
            _summary(["prompt_change"]),
            _plan(), _results(passed=2, failed=1),
        )
        reg = draft.regression_summary
        assert reg["total_runs"] == 3
        assert reg["passed_runs"] == 2
        assert reg["failed_runs"] == 1
        assert len(reg["failing_run_ids"]) == 1
        assert len(reg["run_ids"]) == 3
