"""Issue fingerprinting — deterministic, stable fingerprints for issues and clusters.

Pure module. Uses canonical JSON + SHA-256 for stable, collision-resistant
fingerprints. Inputs are sorted to ensure ordering independence.

Issue fingerprint captures the specific failure shape:
  verdict + affected agents + top categories + failing suite IDs

Cluster fingerprint is broader (omits suite IDs) so similar failures
across different suites group together.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def compute_issue_fingerprint(
    verdict: str,
    affected_agent_ids: list[str],
    top_categories: list[str],
    failing_suite_ids: list[str],
) -> str:
    """Compute a stable SHA-256 fingerprint for an issue.

    Same inputs always produce the same fingerprint regardless of
    list ordering. Uses canonical JSON serialization.
    """
    canonical = json.dumps({
        "v": 1,
        "verdict": verdict,
        "agents": sorted(affected_agent_ids),
        "categories": sorted(top_categories),
        "failing_suites": sorted(failing_suite_ids),
    }, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def compute_cluster_fingerprint(
    affected_agent_ids: list[str],
    top_categories: list[str],
) -> str:
    """Compute a stable SHA-256 fingerprint for a cluster.

    Broader than issue fingerprint — omits failing suite IDs so that
    similar failures across different suites cluster together.
    """
    canonical = json.dumps({
        "v": 1,
        "agents": sorted(affected_agent_ids),
        "categories": sorted(top_categories),
    }, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def compute_issue_severity(
    verdict: str,
    top_categories: list[str],
    failed_runs: int,
    error_runs: int,
) -> str:
    """Deterministic severity from verdict and context.

    - high: failed/error runs, manual review from uncertainty, contract categories
    - medium: budget/economic category with otherwise passing runs
    - low: minor residual (rare)
    """
    cats = set(top_categories)

    if verdict == "error":
        return "high"
    if failed_runs > 0 or error_runs > 0:
        return "high"
    if verdict == "manual_review":
        return "high"
    if cats & {"contract_change", "tool_schema_change", "tool_permission_change"}:
        return "high"
    if "budget_economic_change" in cats:
        return "medium"
    return "low"


def compute_issue_title(
    verdict: str,
    top_categories: list[str],
    affected_agent_count: int,
    failed_runs: int,
) -> str:
    """Generate a deterministic, descriptive issue title."""
    parts: list[str] = []

    if verdict == "error":
        parts.append("Analysis error")
    elif verdict == "manual_review":
        parts.append("Manual review required")
    elif failed_runs > 0:
        parts.append(f"{failed_runs} regression(s) detected")
    else:
        parts.append("Warn-triggering change detected")

    if top_categories:
        parts.append(f"[{', '.join(top_categories[:3])}]")

    if affected_agent_count > 0:
        parts.append(f"({affected_agent_count} agent(s))")

    return " ".join(parts)


def build_evidence_summary(
    verdict: str,
    classification_summary: dict[str, Any],
    regression_summary: dict[str, Any],
    change_set_id: str,
) -> dict[str, Any]:
    """Build structured evidence for the issue record."""
    return {
        "verdict": verdict,
        "change_set_id": change_set_id,
        "total_files": classification_summary.get("total_files", 0),
        "top_categories": classification_summary.get("top_categories", []),
        "total_runs": regression_summary.get("total_runs", 0),
        "failed_runs": regression_summary.get("failed_runs", 0),
        "error_runs": regression_summary.get("error_runs", 0),
        "failing_run_ids": regression_summary.get("failing_run_ids", []),
    }
