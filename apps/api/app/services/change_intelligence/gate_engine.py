"""Gate engine — deterministic gate decision from classified change + run results.

Pure module. No DB access, no GitHub calls, no environment reads.

Stage 3 is warn-mode only. There is no BLOCK verdict.

Decision rules:
- ERROR: analysis pipeline failed; we cannot make a trustworthy verdict
- MANUAL_REVIEW: meaningful uncertainty with no/low coverage
- WARN: any run failed/errored, or contract/schema/permission/budget categories
- PASS: all runs passed, no warn-triggering categories, no manual-review condition
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Categories that trigger WARN even if all runs pass
_WARN_CATEGORIES = frozenset({
    "contract_change",
    "tool_schema_change",
    "tool_permission_change",
    "budget_economic_change",
})

# Categories that signal high uncertainty
_UNCERTAINTY_CATEGORIES = frozenset({"unknown", "runtime_dependency_change"})

# Categories relevant to contract impact
_CONTRACT_CATEGORIES = frozenset({
    "contract_change",
    "tool_schema_change",
    "tool_permission_change",
    "prompt_change",
})


@dataclass
class RunResultSummary:
    """Aggregated results from child suite workflow runs."""

    total_runs: int = 0
    passed_runs: int = 0
    failed_runs: int = 0
    error_runs: int = 0
    run_details: list[dict[str, Any]] = field(default_factory=list)
    # run_details entries: {"run_id": str, "suite_id": str, "status": str}


@dataclass
class GateDecisionDraft:
    """Output of the gate engine — ready for persistence."""

    decision: str  # "pass" | "warn" | "manual_review" | "error"
    confidence: float
    rationale: str
    contract_impact: dict[str, Any] = field(default_factory=dict)
    regression_summary: dict[str, Any] = field(default_factory=dict)
    economic_impact: dict[str, Any] = field(default_factory=dict)


def build_gate_decision(
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    run_results: RunResultSummary,
    execution_error: str | None = None,
) -> GateDecisionDraft:
    """Build a deterministic gate decision.

    Args:
        classification_summary: Output of summarize_classifications().
        plan_snapshot: {affected_agent_ids, total_suites, total_cases,
                        blast_radius, confidence, mode}.
        run_results: Aggregated test run results.
        execution_error: If set, forces ERROR verdict.
    """
    top_categories = set(classification_summary.get("top_categories", []))
    has_unknown = classification_summary.get("has_unknown", False)
    affected_agent_ids = plan_snapshot.get("affected_agent_ids", [])
    plan_confidence = plan_snapshot.get("confidence", 0.5)
    total_suites = plan_snapshot.get("total_suites", 0)

    # --- ERROR: explicit execution failure ---
    if execution_error:
        return _build_error(execution_error, plan_confidence, run_results, top_categories)

    # --- MANUAL_REVIEW: uncertainty with no coverage ---
    if _should_manual_review(top_categories, has_unknown, affected_agent_ids, total_suites):
        return _build_manual_review(
            classification_summary, plan_snapshot, run_results, plan_confidence, top_categories,
        )

    # --- WARN: failed runs or warn-triggering categories ---
    if _should_warn(run_results, top_categories):
        return _build_warn(
            classification_summary, plan_snapshot, run_results, plan_confidence, top_categories,
        )

    # --- PASS: all green ---
    return _build_pass(
        classification_summary, plan_snapshot, run_results, plan_confidence, top_categories,
    )


def _should_manual_review(
    top_categories: set[str],
    has_unknown: bool,
    affected_agent_ids: list[str],
    total_suites: int,
) -> bool:
    """MANUAL_REVIEW when uncertainty is high and coverage is zero."""
    if total_suites > 0:
        return False
    # Zero suites ran AND uncertainty categories present
    if top_categories & _UNCERTAINTY_CATEGORIES:
        return True
    # Zero suites ran but affected agents exist (agents have no suites)
    if affected_agent_ids and total_suites == 0:
        return True
    return False


def _should_warn(run_results: RunResultSummary, top_categories: set[str]) -> bool:
    """WARN when runs failed/errored or warn-triggering categories present."""
    if run_results.failed_runs > 0 or run_results.error_runs > 0:
        return True
    if top_categories & _WARN_CATEGORIES:
        return True
    return False


# --- Builder helpers ---


def _build_error(
    error_msg: str,
    plan_confidence: float,
    run_results: RunResultSummary,
    top_categories: set[str],
) -> GateDecisionDraft:
    confidence = max(0.1, plan_confidence - 0.3)
    return GateDecisionDraft(
        decision="error",
        confidence=round(confidence, 2),
        rationale=f"Analysis pipeline error: {error_msg}",
        contract_impact=_build_contract_impact(top_categories),
        regression_summary=_build_regression_summary(run_results),
        economic_impact=_build_economic_impact(top_categories),
    )


def _build_manual_review(
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    run_results: RunResultSummary,
    plan_confidence: float,
    top_categories: set[str],
) -> GateDecisionDraft:
    # Lower confidence due to no coverage
    confidence = max(0.1, min(0.5, plan_confidence - 0.2))

    reasons: list[str] = []
    if not plan_snapshot.get("affected_agent_ids"):
        reasons.append("no affected agents identified")
    if plan_snapshot.get("total_suites", 0) == 0:
        reasons.append("no test suites available for affected agents")
    if top_categories & _UNCERTAINTY_CATEGORIES:
        reasons.append(
            f"uncertainty categories present: {', '.join(sorted(top_categories & _UNCERTAINTY_CATEGORIES))}"
        )

    rationale = (
        f"Manual review recommended. {'; '.join(reasons)}. "
        f"Top categories: {', '.join(sorted(top_categories))}."
    )

    return GateDecisionDraft(
        decision="manual_review",
        confidence=round(confidence, 2),
        rationale=rationale,
        contract_impact=_build_contract_impact(top_categories),
        regression_summary=_build_regression_summary(run_results),
        economic_impact=_build_economic_impact(top_categories),
    )


def _build_warn(
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    run_results: RunResultSummary,
    plan_confidence: float,
    top_categories: set[str],
) -> GateDecisionDraft:
    # Confidence adjustments
    confidence = plan_confidence
    if run_results.failed_runs > 0:
        confidence -= 0.1
    if run_results.error_runs > 0:
        confidence -= 0.1
    # Raise slightly if most runs passed
    if run_results.total_runs > 0 and run_results.passed_runs > run_results.failed_runs:
        confidence += 0.05
    confidence = max(0.1, min(0.9, confidence))

    reasons: list[str] = []
    if run_results.failed_runs > 0:
        reasons.append(f"{run_results.failed_runs} test run(s) failed")
    if run_results.error_runs > 0:
        reasons.append(f"{run_results.error_runs} test run(s) errored")
    warn_cats = top_categories & _WARN_CATEGORIES
    if warn_cats:
        reasons.append(f"warn-triggering categories: {', '.join(sorted(warn_cats))}")

    rationale = f"Warn: {'; '.join(reasons)}."

    return GateDecisionDraft(
        decision="warn",
        confidence=round(confidence, 2),
        rationale=rationale,
        contract_impact=_build_contract_impact(top_categories),
        regression_summary=_build_regression_summary(run_results),
        economic_impact=_build_economic_impact(top_categories),
    )


def _build_pass(
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    run_results: RunResultSummary,
    plan_confidence: float,
    top_categories: set[str],
) -> GateDecisionDraft:
    # Raise confidence when all suites passed
    confidence = plan_confidence
    if run_results.total_runs > 1 and run_results.passed_runs == run_results.total_runs:
        confidence += 0.05
    confidence = max(0.1, min(0.95, confidence))

    n_runs = run_results.total_runs
    rationale = (
        f"All {n_runs} test run(s) passed. "
        f"No warn-triggering categories detected."
    ) if n_runs > 0 else (
        "No test suites were targeted and no warn-triggering categories detected."
    )

    return GateDecisionDraft(
        decision="pass",
        confidence=round(confidence, 2),
        rationale=rationale,
        contract_impact=_build_contract_impact(top_categories),
        regression_summary=_build_regression_summary(run_results),
        economic_impact=_build_economic_impact(top_categories),
    )


# --- Structured impact builders ---


def _build_regression_summary(run_results: RunResultSummary) -> dict[str, Any]:
    failing_details = [
        d for d in run_results.run_details
        if d.get("status") in ("failed", "error")
    ]
    return {
        "total_runs": run_results.total_runs,
        "passed_runs": run_results.passed_runs,
        "failed_runs": run_results.failed_runs,
        "error_runs": run_results.error_runs,
        "run_ids": [d["run_id"] for d in run_results.run_details],
        "failing_suite_ids": sorted(set(
            d.get("suite_id", "") for d in failing_details
        )),
        "failing_run_ids": [d["run_id"] for d in failing_details],
    }


def _build_contract_impact(top_categories: set[str]) -> dict[str, Any]:
    """Deterministic contract impact from categories only.

    No precise contract diff is available in this checkpoint.
    """
    contract_cats = top_categories & _CONTRACT_CATEGORIES
    return {
        "detected": bool(contract_cats),
        "categories": sorted(contract_cats),
        "precise_diff_available": False,
        "summary": (
            f"Change categories that may affect agent contracts: {', '.join(sorted(contract_cats))}. "
            f"Precise contract diffing is not yet implemented."
        ) if contract_cats else "No contract-affecting categories detected.",
    }


def _build_economic_impact(top_categories: set[str]) -> dict[str, Any]:
    """Deterministic economic impact from categories only.

    No cost projection is available in this checkpoint.
    """
    has_budget = "budget_economic_change" in top_categories
    return {
        "detected": has_budget,
        "projection_available": False,
        "summary": (
            "Budget/economic configuration changes detected. "
            "Cost projection is not yet implemented."
        ) if has_budget else "No budget/economic changes detected.",
    }
