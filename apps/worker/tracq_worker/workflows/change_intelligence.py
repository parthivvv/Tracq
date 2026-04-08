"""ChangeIntelligenceWorkflow — durable PR change analysis pipeline.

Orchestrates the full lifecycle of change intelligence for a PR:
1. Load ChangeSet context (installation, repo, PR)
2. Fetch PR files from GitHub and classify them
3. Persist file classifications and summary
4. Build and persist RunPlan
5. Create pending TestRun rows and launch child SuiteRunWorkflows
6. Wait for all child workflows to complete
7. Build and persist GateDecision
8. Post GitHub Check Run (non-blocking, warn-mode)
9. Upsert Issue/Cluster records for WARN/MANUAL_REVIEW

Child workflows are launched sequentially for simplicity and determinism.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

from app.workflows_shared import ChangeIntelligenceInput


@dataclass
class ChangeIntelligenceOutput:
    """Output from the ChangeIntelligenceWorkflow."""

    status: str  # "completed" | "completed_empty" | "errored"
    plan_id: str
    gate_decision_id: str
    decision: str  # "pass" | "warn" | "manual_review" | "error"
    total_suites: int
    total_cases: int
    child_results: list[dict] = field(default_factory=list)


# Retry policy for activities that do DB/HTTP work
_IO_RETRY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
)


def _build_run_results(child_results: list[dict]) -> dict[str, Any]:
    """Convert child workflow outputs into RunResultSummary-compatible dict."""
    total = len(child_results)
    passed = sum(1 for r in child_results if r.get("status") == "passed")
    failed = sum(1 for r in child_results if r.get("status") == "failed")
    errored = total - passed - failed
    return {
        "total_runs": total,
        "passed_runs": passed,
        "failed_runs": failed,
        "error_runs": errored,
        "run_details": child_results,
    }


def _build_plan_snapshot(
    plan_id: str,
    plan_result: dict[str, Any],
    affected_agent_ids: list[str],
    test_run_ids: list[str],
) -> dict[str, Any]:
    """Build plan snapshot dict for gate engine and report renderer.

    Uses real confidence and blast_radius from the persisted RunPlan,
    not hardcoded values. test_run_ids come from create_test_runs_for_plan.
    """
    return {
        "plan_id": plan_id,
        "affected_agent_ids": affected_agent_ids,
        "total_suites": plan_result.get("total_suites", 0),
        "total_cases": plan_result.get("total_cases", 0),
        "blast_radius": plan_result.get("blast_radius", "unknown"),
        "confidence": plan_result.get("confidence", 0.5),
        "mode": "warn",
        "test_run_ids": test_run_ids,
    }


@workflow.defn
class ChangeIntelligenceWorkflow:
    """Durable change intelligence pipeline.

    Every step is a Temporal activity — if the worker crashes mid-run,
    Temporal resumes from the last completed activity.
    """

    @workflow.run
    async def run(self, input: ChangeIntelligenceInput) -> ChangeIntelligenceOutput:
        change_set_id = input.change_set_id
        plan_id = ""
        org_id = ""
        classification_summary: dict[str, Any] = {}
        plan_result: dict[str, Any] = {}
        affected_agent_ids: list[str] = []

        try:
            # 1. Load ChangeSet + installation context
            context = await workflow.execute_activity(
                "load_change_set_context",
                args=[change_set_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=_IO_RETRY,
            )

            if not context:
                await workflow.execute_activity(
                    "mark_change_set_errored",
                    args=[change_set_id, "Installation not found or not ACTIVE"],
                    start_to_close_timeout=timedelta(seconds=10),
                )
                return ChangeIntelligenceOutput(
                    status="errored", plan_id="", gate_decision_id="",
                    decision="error", total_suites=0, total_cases=0,
                )

            org_id = context["org_id"]

            # 2. Fetch PR files, classify, and map to agents
            classification_result = await workflow.execute_activity(
                "fetch_and_classify_pr_files",
                args=[context],
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=_IO_RETRY,
            )

            classification_summary = classification_result["summary"]
            affected_agent_ids = classification_result["affected_agent_ids"]

            # 3. Persist file classifications and summary
            await workflow.execute_activity(
                "persist_classification",
                args=[change_set_id, classification_result["file_rows"], classification_summary],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=_IO_RETRY,
            )

            # 4. Build and persist RunPlan
            plan_result = await workflow.execute_activity(
                "build_and_persist_run_plan",
                args=[change_set_id, org_id, affected_agent_ids, classification_summary],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=_IO_RETRY,
            )

            plan_id = plan_result["plan_id"]
            total_suites = plan_result["total_suites"]
            total_cases = plan_result["total_cases"]

            # 4b. Set workflow_id on the RunPlan
            await workflow.execute_activity(
                "set_run_plan_workflow_id",
                args=[plan_id, workflow.info().workflow_id],
                start_to_close_timeout=timedelta(seconds=10),
            )

            # 5-7. Execute suites (or skip if empty)
            child_results: list[dict] = []
            test_run_ids: list[str] = []
            if total_suites > 0:
                # 5. Create pending TestRun rows
                runs = await workflow.execute_activity(
                    "create_test_runs_for_plan",
                    args=[plan_id, org_id, plan_result["items"]],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=_IO_RETRY,
                )
                test_run_ids = [r["run_id"] for r in runs]

                # 6. Launch child SuiteRunWorkflows sequentially
                for run_info in runs:
                    run_id = run_info["run_id"]
                    suite_id = run_info["suite_id"]

                    child_output = await workflow.execute_child_workflow(
                        "SuiteRunWorkflow",
                        args=[{
                            "org_id": org_id,
                            "suite_id": suite_id,
                            "run_id": run_id,
                            "trigger": "change_intelligence",
                        }],
                        id=f"suite-run-{run_id}",
                        task_queue=input.suite_task_queue,
                        execution_timeout=timedelta(minutes=30),
                    )

                    child_results.append({
                        "run_id": run_id,
                        "suite_id": suite_id,
                        "status": child_output.status if hasattr(child_output, "status") else str(child_output),
                    })

            # 7. Finalize RunPlan — orchestration completed successfully
            await workflow.execute_activity(
                "finalize_run_plan",
                args=[plan_id, change_set_id, "completed"],
                start_to_close_timeout=timedelta(seconds=10),
            )

            # 8. Build gate decision using real plan values
            run_results = _build_run_results(child_results)
            plan_snapshot = _build_plan_snapshot(
                plan_id, plan_result, affected_agent_ids, test_run_ids,
            )

            gate_data = await workflow.execute_activity(
                "build_gate_decision_activity",
                args=[classification_summary, plan_snapshot, run_results],
                start_to_close_timeout=timedelta(seconds=10),
            )

            # 9. Persist gate decision
            gate_decision_id = await workflow.execute_activity(
                "persist_gate_decision",
                args=[change_set_id, org_id, plan_id, gate_data],
                start_to_close_timeout=timedelta(seconds=15),
                retry_policy=_IO_RETRY,
            )

            # Update ChangeSet to DECIDED
            await workflow.execute_activity(
                "mark_change_set_decided",
                args=[change_set_id],
                start_to_close_timeout=timedelta(seconds=10),
            )

            # 10. Post GitHub Check Run (best-effort, non-blocking)
            await workflow.execute_activity(
                "publish_gate_check",
                args=[change_set_id, gate_decision_id, gate_data],
                start_to_close_timeout=timedelta(seconds=30),
            )

            # 11. Upsert issues for WARN/MANUAL_REVIEW (best-effort)
            decision = gate_data.get("decision", "pass")
            if decision in ("warn", "manual_review"):
                await workflow.execute_activity(
                    "upsert_gate_issue_records",
                    args=[org_id, change_set_id, gate_data, plan_snapshot, classification_summary],
                    start_to_close_timeout=timedelta(seconds=15),
                )

            return ChangeIntelligenceOutput(
                status="completed" if total_suites > 0 else "completed_empty",
                plan_id=plan_id,
                gate_decision_id=gate_decision_id,
                decision=decision,
                total_suites=total_suites,
                total_cases=total_cases,
                child_results=child_results,
            )

        except Exception as e:
            error_msg = str(e)[:500]
            workflow.logger.error(
                "ChangeIntelligenceWorkflow failed for %s: %s",
                change_set_id, error_msg,
            )

            # Best-effort: persist error gate decision if we have context
            if plan_id and org_id:
                try:
                    error_gate_data = {
                        "decision": "error",
                        "confidence": 0.1,
                        "rationale": f"Orchestration error: {error_msg}",
                        "contract_impact": {},
                        "regression_summary": {},
                        "economic_impact": {},
                        "report_markdown": f"# Tracq Agent QA: ERROR\n\nOrchestration error: {error_msg}",
                    }
                    gate_id = await workflow.execute_activity(
                        "persist_gate_decision",
                        args=[change_set_id, org_id, plan_id, error_gate_data],
                        start_to_close_timeout=timedelta(seconds=10),
                    )
                    await workflow.execute_activity(
                        "publish_gate_check",
                        args=[change_set_id, gate_id, error_gate_data],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                except Exception:
                    workflow.logger.error("Failed to persist error gate decision")

            if plan_id:
                try:
                    await workflow.execute_activity(
                        "finalize_run_plan",
                        args=[plan_id, change_set_id, "failed", error_msg],
                        start_to_close_timeout=timedelta(seconds=10),
                    )
                except Exception:
                    pass
            else:
                try:
                    await workflow.execute_activity(
                        "mark_change_set_errored",
                        args=[change_set_id, error_msg],
                        start_to_close_timeout=timedelta(seconds=10),
                    )
                except Exception:
                    pass

            raise
