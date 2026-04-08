"""Report renderer — markdown report for GitHub Check Run output.

Pure and deterministic. No DB, no HTTP, no environment reads.
Generates an explainable markdown report from gate decision data.
"""

from __future__ import annotations

from typing import Any

from app.services.change_intelligence.gate_engine import GateDecisionDraft

_VERDICT_EMOJI = {
    "pass": "PASS",
    "warn": "WARN",
    "manual_review": "MANUAL REVIEW",
    "error": "ERROR",
}

_VERDICT_HEADLINE = {
    "pass": "All checks passed",
    "warn": "Issues detected — review recommended",
    "manual_review": "Manual review required — insufficient coverage",
    "error": "Analysis error — results may be incomplete",
}


def render_gate_report(
    draft: GateDecisionDraft,
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    issue_ids: list[str] | None = None,
) -> str:
    """Render a markdown report for the GitHub Check Run body.

    Args:
        draft: The gate decision draft from gate_engine.
        classification_summary: From the diff classifier.
        plan_snapshot: RunPlan metadata.
        issue_ids: Issue IDs created for this decision (if any).
    """
    sections: list[str] = []

    sections.append(_render_headline(draft))
    sections.append(_render_summary(draft))
    sections.append(_render_classification(classification_summary))
    sections.append(_render_agents_blast(plan_snapshot))
    sections.append(_render_run_plan(plan_snapshot))
    sections.append(_render_regression(draft))
    sections.append(_render_contract_impact(draft))
    sections.append(_render_economic_impact(draft))
    sections.append(_render_rationale(draft))
    if issue_ids:
        sections.append(_render_issues(issue_ids))
    sections.append(_render_limitations())

    return "\n\n".join(s for s in sections if s)


def render_check_summary(draft: GateDecisionDraft) -> str:
    """Short summary for the GitHub Check Run summary field."""
    verdict = _VERDICT_EMOJI.get(draft.decision, draft.decision.upper())
    return f"[{verdict}] {_VERDICT_HEADLINE.get(draft.decision, draft.decision)}"


def render_check_title(draft: GateDecisionDraft) -> str:
    """Title for the GitHub Check Run."""
    verdict = _VERDICT_EMOJI.get(draft.decision, draft.decision.upper())
    return f"Tracq Agent QA — {verdict}"


# --- Section renderers ---


def _render_headline(draft: GateDecisionDraft) -> str:
    verdict = _VERDICT_EMOJI.get(draft.decision, draft.decision.upper())
    headline = _VERDICT_HEADLINE.get(draft.decision, "")
    return f"# Tracq Agent QA: {verdict}\n\n**{headline}**"


def _render_summary(draft: GateDecisionDraft) -> str:
    reg = draft.regression_summary
    total = reg.get("total_runs", 0)
    passed = reg.get("passed_runs", 0)
    failed = reg.get("failed_runs", 0)
    errored = reg.get("error_runs", 0)

    lines = ["## Summary"]
    if total > 0:
        lines.append(f"- **{total}** test run(s): {passed} passed, {failed} failed, {errored} errored")
    else:
        lines.append("- No test runs were executed")
    lines.append(f"- Confidence: **{draft.confidence:.0%}**")
    lines.append(f"- Decision: **{draft.decision.upper()}** (warn-mode, non-blocking)")
    return "\n".join(lines)


def _render_classification(classification_summary: dict[str, Any]) -> str:
    total_files = classification_summary.get("total_files", 0)
    top = classification_summary.get("top_categories", [])
    has_unknown = classification_summary.get("has_unknown", False)

    lines = ["## Change Classification"]
    lines.append(f"- **{total_files}** file(s) analyzed")
    if top:
        lines.append(f"- Top categories: {', '.join(top[:5])}")
    if has_unknown:
        lines.append("- Some files could not be classified (`unknown`)")
    return "\n".join(lines)


def _render_agents_blast(plan_snapshot: dict[str, Any]) -> str:
    agents = plan_snapshot.get("affected_agent_ids", [])
    blast = plan_snapshot.get("blast_radius", "unknown")

    lines = ["## Affected Agents"]
    if agents:
        lines.append(f"- **{len(agents)}** agent(s) affected")
        lines.append(f"- Blast radius: **{blast}**")
    else:
        lines.append("- No agents were identified as affected by this change")
    return "\n".join(lines)


def _render_run_plan(plan_snapshot: dict[str, Any]) -> str:
    total_suites = plan_snapshot.get("total_suites", 0)
    total_cases = plan_snapshot.get("total_cases", 0)

    lines = ["## Run Plan"]
    if total_suites > 0:
        lines.append(f"- **{total_suites}** suite(s), **{total_cases}** case(s) targeted")
        lines.append("- Selection: v1 agent-scoped (all non-empty suites per affected agent)")
    else:
        lines.append("- No test suites were targeted")
        if plan_snapshot.get("affected_agent_ids"):
            lines.append("- Affected agents have no test suites with cases")
        else:
            lines.append("- No agents were affected, so no suites were selected")
    return "\n".join(lines)


def _render_regression(draft: GateDecisionDraft) -> str:
    reg = draft.regression_summary
    if not reg or reg.get("total_runs", 0) == 0:
        return "## Regression Results\n\nNo test runs were executed."

    lines = ["## Regression Results"]
    lines.append(f"| Metric | Count |")
    lines.append(f"|--------|-------|")
    lines.append(f"| Passed | {reg.get('passed_runs', 0)} |")
    lines.append(f"| Failed | {reg.get('failed_runs', 0)} |")
    lines.append(f"| Errored | {reg.get('error_runs', 0)} |")
    lines.append(f"| Total | {reg.get('total_runs', 0)} |")

    failing_ids = reg.get("failing_run_ids", [])
    if failing_ids:
        lines.append(f"\nFailing run IDs: {', '.join(failing_ids[:10])}")

    return "\n".join(lines)


def _render_contract_impact(draft: GateDecisionDraft) -> str:
    ci = draft.contract_impact
    lines = ["## Contract Impact"]
    if ci.get("detected"):
        lines.append(f"- Categories: {', '.join(ci.get('categories', []))}")
        lines.append(f"- {ci.get('summary', '')}")
    else:
        lines.append("- No contract-affecting changes detected")
    return "\n".join(lines)


def _render_economic_impact(draft: GateDecisionDraft) -> str:
    ei = draft.economic_impact
    lines = ["## Economic Impact"]
    if ei.get("detected"):
        lines.append(f"- {ei.get('summary', '')}")
    else:
        lines.append("- No budget/economic changes detected")
    return "\n".join(lines)


def _render_rationale(draft: GateDecisionDraft) -> str:
    return f"## Rationale\n\n{draft.rationale}"


def _render_issues(issue_ids: list[str]) -> str:
    lines = ["## Linked Issues"]
    for iid in issue_ids[:10]:
        lines.append(f"- Issue `{iid}`")
    return "\n".join(lines)


def _render_limitations() -> str:
    return (
        "## Limitations\n\n"
        "- **Stage 3 warn-mode**: This check is non-blocking and informational only.\n"
        "- **v1 targeting**: All non-empty suites per affected agent are run. "
        "Per-suite/per-case coverage targeting is not yet available.\n"
        "- **No precise contract diff**: Contract impact is inferred from file categories, "
        "not from actual YAML diffing.\n"
        "- **No cost projection**: Economic impact is detected but not quantified.\n"
        "\n*Generated by Tracq Agent QA*"
    )
