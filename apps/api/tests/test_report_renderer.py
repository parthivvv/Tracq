"""Tests for the report renderer — markdown report generation."""

from __future__ import annotations

from app.services.change_intelligence.gate_engine import GateDecisionDraft
from app.services.change_intelligence.report_renderer import (
    render_check_summary,
    render_check_title,
    render_gate_report,
)


def _draft(decision: str = "pass", confidence: float = 0.8, rationale: str = "test") -> GateDecisionDraft:
    return GateDecisionDraft(
        decision=decision,
        confidence=confidence,
        rationale=rationale,
        contract_impact={"detected": False, "categories": [], "precise_diff_available": False, "summary": "None."},
        regression_summary={"total_runs": 2, "passed_runs": 2, "failed_runs": 0, "error_runs": 0, "run_ids": ["r1", "r2"], "failing_suite_ids": [], "failing_run_ids": []},
        economic_impact={"detected": False, "projection_available": False, "summary": "None."},
    )


def _summary(top_categories: list[str] = None, has_unknown: bool = False) -> dict:
    cats = top_categories or ["prompt_change"]
    return {"total_files": 3, "top_categories": cats, "has_unknown": has_unknown, "category_counts": {c: 1 for c in cats}}


def _plan(agents: list[str] = None, suites: int = 2, cases: int = 10) -> dict:
    return {"affected_agent_ids": agents or ["agent-1"], "total_suites": suites, "total_cases": cases, "blast_radius": "narrow", "confidence": 0.8}


class TestRequiredSections:
    def test_pass_report_has_all_sections(self):
        report = render_gate_report(_draft("pass"), _summary(), _plan())
        for section in ["Summary", "Change Classification", "Affected Agents",
                        "Run Plan", "Regression Results", "Contract Impact",
                        "Economic Impact", "Rationale", "Limitations"]:
            assert f"## {section}" in report

    def test_warn_report_has_all_sections(self):
        draft = _draft("warn", rationale="1 test run(s) failed")
        draft.regression_summary["failed_runs"] = 1
        draft.regression_summary["failing_run_ids"] = ["r-fail"]
        report = render_gate_report(draft, _summary(), _plan())
        assert "## Regression Results" in report
        assert "r-fail" in report


class TestHonesty:
    def test_empty_plan_manual_review_is_honest(self):
        draft = _draft("manual_review", rationale="No suites available")
        report = render_gate_report(draft, _summary(["unknown"], has_unknown=True), _plan(suites=0, cases=0))
        assert "No test suites were targeted" in report
        assert "unknown" in report.lower()

    def test_pass_report_no_fake_claims(self):
        report = render_gate_report(_draft("pass"), _summary(), _plan())
        assert "warn-mode" in report.lower()
        assert "non-blocking" in report.lower()

    def test_limitations_section_present(self):
        report = render_gate_report(_draft("pass"), _summary(), _plan())
        assert "No precise contract diff" in report
        assert "No cost projection" in report
        assert "v1 targeting" in report


class TestCheckHelpers:
    def test_check_title_includes_verdict(self):
        assert "PASS" in render_check_title(_draft("pass"))
        assert "WARN" in render_check_title(_draft("warn"))
        assert "ERROR" in render_check_title(_draft("error"))

    def test_check_summary_includes_verdict(self):
        assert "PASS" in render_check_summary(_draft("pass"))


class TestLinkedIssues:
    def test_issues_section_included_when_present(self):
        report = render_gate_report(_draft("warn"), _summary(), _plan(), issue_ids=["iss-1"])
        assert "## Linked Issues" in report
        assert "iss-1" in report

    def test_issues_section_absent_when_empty(self):
        report = render_gate_report(_draft("pass"), _summary(), _plan())
        assert "## Linked Issues" not in report
