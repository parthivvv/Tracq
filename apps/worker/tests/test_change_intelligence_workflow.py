"""ChangeIntelligenceWorkflow tests.

Uses temporalio.testing.WorkflowEnvironment for sandboxed workflow
execution. No external Temporal server required.

Mock activities verify the orchestration logic: ordering, error handling,
status transitions, gate decisions, check posting, and issue creation.
"""

from __future__ import annotations

import concurrent.futures

import pytest
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from app.workflows_shared import ChangeIntelligenceInput
from tracq_worker.workflows.change_intelligence import (
    ChangeIntelligenceOutput,
    ChangeIntelligenceWorkflow,
)
from tracq_worker.workflows.suite_run import SuiteRunWorkflow

_TEST_QUEUE = "test-ci-queue"
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)

_activity_calls: list[str] = []


def _reset_calls():
    _activity_calls.clear()


# --- Mock activities ---


@activity.defn(name="load_change_set_context")
def mock_load_context(change_set_id: str) -> dict | None:
    _activity_calls.append("load_change_set_context")
    return {
        "change_set_id": change_set_id,
        "org_id": "org-1",
        "installation_id": "inst-1",
        "installation_github_id": 12345,
        "api_base_url": "https://api.github.com",
        "repo_owner": "test-org",
        "repo_name": "test-repo",
        "repo_full_name": "test-org/test-repo",
        "pr_number": 42,
        "head_sha": "abc123",
    }


@activity.defn(name="load_change_set_context")
def mock_load_context_not_found(change_set_id: str) -> dict | None:
    _activity_calls.append("load_change_set_context")
    return None


@activity.defn(name="fetch_and_classify_pr_files")
def mock_classify(context: dict) -> dict:
    _activity_calls.append("fetch_and_classify_pr_files")
    return {
        "summary": {
            "total_files": 2,
            "top_categories": ["prompt_change"],
            "has_unknown": False,
            "category_counts": {"prompt_change": 2},
            "avg_confidence": 0.9,
            "affected_agent_ids": ["agent-1"],
        },
        "file_rows": [
            {"file_path": "prompts/system.txt", "change_type": "modified",
             "patch_preview": "", "categories": [{"category": "prompt_change", "confidence": 0.9, "reason": "test"}],
             "matched_agent_ids": ["agent-1"]},
        ],
        "affected_agent_ids": ["agent-1"],
    }


@activity.defn(name="fetch_and_classify_pr_files")
def mock_classify_no_agents(context: dict) -> dict:
    _activity_calls.append("fetch_and_classify_pr_files")
    return {
        "summary": {
            "total_files": 1,
            "top_categories": ["unknown"],
            "has_unknown": True,
            "category_counts": {"unknown": 1},
            "avg_confidence": 0.5,
            "affected_agent_ids": [],
        },
        "file_rows": [],
        "affected_agent_ids": [],
    }


@activity.defn(name="persist_classification")
def mock_persist_classification(change_set_id: str, file_rows: list, summary: dict) -> None:
    _activity_calls.append("persist_classification")


@activity.defn(name="build_and_persist_run_plan")
def mock_build_plan_with_suites(
    change_set_id: str, org_id: str, affected_agent_ids: list, classification_summary: dict,
) -> dict:
    _activity_calls.append("build_and_persist_run_plan")
    return {"plan_id": "plan-1", "total_suites": 1, "total_cases": 5,
            "confidence": 0.8, "blast_radius": "narrow",
            "items": [{"suite_id": "suite-1", "agent_id": "agent-1", "case_count": 5}]}


@activity.defn(name="build_and_persist_run_plan")
def mock_build_plan_empty(
    change_set_id: str, org_id: str, affected_agent_ids: list, classification_summary: dict,
) -> dict:
    _activity_calls.append("build_and_persist_run_plan")
    return {"plan_id": "plan-empty", "total_suites": 0, "total_cases": 0,
            "confidence": 0.3, "blast_radius": "unknown", "items": []}


@activity.defn(name="create_test_runs_for_plan")
def mock_create_runs(plan_id: str, org_id: str, items: list) -> list:
    _activity_calls.append("create_test_runs_for_plan")
    return [{"run_id": "run-1", "suite_id": "suite-1"}]


@activity.defn(name="set_run_plan_workflow_id")
def mock_set_workflow_id(plan_id: str, workflow_id: str) -> None:
    _activity_calls.append("set_run_plan_workflow_id")


@activity.defn(name="finalize_run_plan")
def mock_finalize(plan_id: str, change_set_id: str, status: str, error_message: str = "") -> None:
    _activity_calls.append(f"finalize_run_plan:{status}")


@activity.defn(name="mark_change_set_errored")
def mock_mark_errored(change_set_id: str, error_message: str) -> None:
    _activity_calls.append("mark_change_set_errored")


@activity.defn(name="mark_change_set_decided")
def mock_mark_decided(change_set_id: str) -> None:
    _activity_calls.append("mark_change_set_decided")


@activity.defn(name="build_gate_decision_activity")
def mock_build_gate_pass(
    classification_summary: dict, plan_snapshot: dict, run_results_dict: dict,
) -> dict:
    _activity_calls.append("build_gate_decision_activity")
    return {
        "decision": "pass", "confidence": 0.85,
        "rationale": "All tests passed.",
        "contract_impact": {"detected": False}, "regression_summary": {"total_runs": 1, "passed_runs": 1, "failed_runs": 0, "error_runs": 0},
        "economic_impact": {"detected": False}, "report_markdown": "# PASS",
    }


@activity.defn(name="build_gate_decision_activity")
def mock_build_gate_warn(
    classification_summary: dict, plan_snapshot: dict, run_results_dict: dict,
) -> dict:
    _activity_calls.append("build_gate_decision_activity")
    return {
        "decision": "warn", "confidence": 0.6,
        "rationale": "1 run failed.",
        "contract_impact": {}, "regression_summary": {"total_runs": 1, "failed_runs": 1},
        "economic_impact": {}, "report_markdown": "# WARN",
    }


@activity.defn(name="build_gate_decision_activity")
def mock_build_gate_manual_review(
    classification_summary: dict, plan_snapshot: dict, run_results_dict: dict,
) -> dict:
    _activity_calls.append("build_gate_decision_activity")
    return {
        "decision": "manual_review", "confidence": 0.3,
        "rationale": "No coverage.", "contract_impact": {},
        "regression_summary": {}, "economic_impact": {}, "report_markdown": "# MANUAL REVIEW",
    }


@activity.defn(name="persist_gate_decision")
def mock_persist_gate(change_set_id: str, org_id: str, plan_id: str, decision_data: dict) -> str:
    _activity_calls.append(f"persist_gate_decision:{decision_data['decision']}")
    return "gate-1"


@activity.defn(name="publish_gate_check")
def mock_publish_check(change_set_id: str, gate_decision_id: str, decision_data: dict) -> None:
    _activity_calls.append("publish_gate_check")


@activity.defn(name="upsert_gate_issue_records")
def mock_upsert_issues(
    org_id: str, change_set_id: str, decision_data: dict, plan_snapshot: dict, classification_summary: dict,
) -> list:
    _activity_calls.append("upsert_gate_issue_records")
    return ["issue-1"]


# Suite run activities for child workflows
@activity.defn(name="update_run_status")
def mock_update_run_status(run_id: str, status: str, passed: int = 0, failed: int = 0, errors: int = 0, duration_ms: int = 0) -> None:
    pass


@activity.defn(name="load_suite_and_cases")
def mock_load_suite(suite_id: str, org_id: str, case_ids: list | None = None) -> dict | None:
    return {"suite_id": suite_id, "agent_id": "agent-1", "org_id": org_id, "name": "test-suite",
            "cases": [{"id": "case-1", "name": "case", "captured_state": {"system_prompt": "test", "tool_definitions": []}, "assertions": [], "chaos_config": {}}]}


@activity.defn(name="load_contract")
def mock_load_contract(org_id: str, agent_id: str) -> dict | None:
    return None


@activity.defn(name="compute_run_baselines")
def mock_baselines(org_id: str, agent_id: str) -> dict | None:
    return None


@activity.defn(name="run_single_case")
def mock_run_case(run_id: str, case_data: dict, contract_data: dict | None, baselines_data: dict | None) -> dict:
    return {"status": "passed", "case_id": case_data["id"]}


# --- Activity sets ---

_HAPPY_PATH = [
    mock_load_context, mock_classify, mock_persist_classification,
    mock_build_plan_with_suites, mock_create_runs, mock_set_workflow_id,
    mock_finalize, mock_mark_errored, mock_mark_decided,
    mock_build_gate_pass, mock_persist_gate, mock_publish_check, mock_upsert_issues,
    mock_update_run_status, mock_load_suite, mock_load_contract, mock_baselines, mock_run_case,
]

_EMPTY_PLAN = [
    mock_load_context, mock_classify_no_agents, mock_persist_classification,
    mock_build_plan_empty, mock_create_runs, mock_set_workflow_id,
    mock_finalize, mock_mark_errored, mock_mark_decided,
    mock_build_gate_manual_review, mock_persist_gate, mock_publish_check, mock_upsert_issues,
    mock_update_run_status, mock_load_suite, mock_load_contract, mock_baselines, mock_run_case,
]

_NOT_FOUND = [
    mock_load_context_not_found, mock_classify, mock_persist_classification,
    mock_build_plan_with_suites, mock_create_runs, mock_set_workflow_id,
    mock_finalize, mock_mark_errored, mock_mark_decided,
    mock_build_gate_pass, mock_persist_gate, mock_publish_check, mock_upsert_issues,
    mock_update_run_status, mock_load_suite, mock_load_contract, mock_baselines, mock_run_case,
]


@pytest.mark.asyncio
async def test_happy_path_full_pipeline():
    """Full flow: classify -> plan -> run suites -> gate PASS -> check -> no issues."""
    _reset_calls()
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue=_TEST_QUEUE,
                          workflows=[ChangeIntelligenceWorkflow, SuiteRunWorkflow],
                          activities=_HAPPY_PATH, activity_executor=_executor):
            result = await env.client.execute_workflow(
                ChangeIntelligenceWorkflow.run,
                ChangeIntelligenceInput(change_set_id="cs-1", suite_task_queue=_TEST_QUEUE),
                id="test-happy", task_queue=_TEST_QUEUE,
            )
            assert result.decision == "pass"
            assert result.gate_decision_id == "gate-1"
            assert "persist_gate_decision:pass" in _activity_calls
            assert "publish_gate_check" in _activity_calls
            assert "mark_change_set_decided" in _activity_calls
            assert "set_run_plan_workflow_id" in _activity_calls
            # PASS should NOT create issues
            assert "upsert_gate_issue_records" not in _activity_calls


@pytest.mark.asyncio
async def test_empty_plan_gets_manual_review():
    """Zero-suite uncertain path -> MANUAL_REVIEW -> issues created."""
    _reset_calls()
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue=_TEST_QUEUE,
                          workflows=[ChangeIntelligenceWorkflow, SuiteRunWorkflow],
                          activities=_EMPTY_PLAN, activity_executor=_executor):
            result = await env.client.execute_workflow(
                ChangeIntelligenceWorkflow.run,
                ChangeIntelligenceInput(change_set_id="cs-empty", suite_task_queue=_TEST_QUEUE),
                id="test-empty", task_queue=_TEST_QUEUE,
            )
            assert result.decision == "manual_review"
            assert result.status == "completed_empty"
            assert "persist_gate_decision:manual_review" in _activity_calls
            assert "publish_gate_check" in _activity_calls
            # MANUAL_REVIEW SHOULD create issues
            assert "upsert_gate_issue_records" in _activity_calls


@pytest.mark.asyncio
async def test_installation_not_found_marks_errored():
    """Missing installation -> errored, no gate decision."""
    _reset_calls()
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue=_TEST_QUEUE,
                          workflows=[ChangeIntelligenceWorkflow, SuiteRunWorkflow],
                          activities=_NOT_FOUND, activity_executor=_executor):
            result = await env.client.execute_workflow(
                ChangeIntelligenceWorkflow.run,
                ChangeIntelligenceInput(change_set_id="cs-missing", suite_task_queue=_TEST_QUEUE),
                id="test-not-found", task_queue=_TEST_QUEUE,
            )
            assert result.status == "errored"
            assert result.decision == "error"
            assert "mark_change_set_errored" in _activity_calls


@pytest.mark.asyncio
async def test_no_block_mode_leaks():
    """Checkpoint 4 stays warn-mode — no block verdict in any path."""
    _reset_calls()
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue=_TEST_QUEUE,
                          workflows=[ChangeIntelligenceWorkflow, SuiteRunWorkflow],
                          activities=_HAPPY_PATH, activity_executor=_executor):
            result = await env.client.execute_workflow(
                ChangeIntelligenceWorkflow.run,
                ChangeIntelligenceInput(change_set_id="cs-no-block", suite_task_queue=_TEST_QUEUE),
                id="test-no-block", task_queue=_TEST_QUEUE,
            )
            assert result.decision != "block"
            for call in _activity_calls:
                assert "block" not in call.lower()
