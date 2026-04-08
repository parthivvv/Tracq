"""Shared workflow types used by both the API (to start workflows)
and the worker (to execute them).

Keep this minimal — only dataclasses for workflow inputs/outputs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SuiteRunInput:
    """Input to the SuiteRunWorkflow."""

    org_id: str
    suite_id: str
    run_id: str
    trigger: str
    case_ids: list[str] | None = None  # If set, run only these cases (scenario-scoped)


@dataclass
class ChangeIntelligenceInput:
    """Input to the ChangeIntelligenceWorkflow."""

    change_set_id: str
    suite_task_queue: str = "tracq-suite-runs"
