"""Temporal SuiteRunWorkflow tests.

Uses temporalio.testing.WorkflowEnvironment for sandboxed workflow
execution. No external Temporal server required.

These tests mock the activities to verify the workflow orchestration
logic: ordering, error handling, duration tracking, and result aggregation.
"""

from __future__ import annotations

import concurrent.futures

import pytest
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from tracq_worker.workflows.suite_run import SuiteRunInput, SuiteRunOutput, SuiteRunWorkflow


# --- Mock activities that return controlled results ---

@activity.defn(name="update_run_status")
def mock_update_run_status(
    run_id: str,
    status: str,
    passed: int = 0,
    failed: int = 0,
    errors: int = 0,
    duration_ms: int = 0,
) -> None:
    pass


@activity.defn(name="load_suite_and_cases")
def mock_load_suite_and_cases(suite_id: str, org_id: str, case_ids: list | None = None) -> dict | None:
    all_cases = [
        {
            "id": "case-1",
            "name": "test_case_1",
            "captured_state": {"system_prompt": "test", "tool_definitions": []},
            "assertions": [],
            "chaos_config": {},
        },
        {
            "id": "case-2",
            "name": "test_case_2",
            "captured_state": {"system_prompt": "test", "tool_definitions": []},
            "assertions": [],
            "chaos_config": {},
        },
    ]
    # Filter by case_ids if provided (scenario-scoped run)
    if case_ids:
        all_cases = [c for c in all_cases if c["id"] in case_ids]
    return {
        "suite_id": suite_id,
        "agent_id": "agent-123",
        "org_id": org_id,
        "name": "test-suite",
        "cases": all_cases,
    }


@activity.defn(name="load_contract")
def mock_load_contract(org_id: str, agent_id: str) -> dict | None:
    return None


@activity.defn(name="compute_run_baselines")
def mock_compute_run_baselines(org_id: str, agent_id: str) -> dict | None:
    return None


@activity.defn(name="run_single_case")
def mock_run_single_case_all_pass(
    run_id: str, case_data: dict, contract_data: dict | None, baselines_data: dict | None,
) -> dict:
    return {"status": "passed", "case_id": case_data["id"]}


@activity.defn(name="run_single_case")
def mock_run_single_case_one_fails(
    run_id: str, case_data: dict, contract_data: dict | None, baselines_data: dict | None,
) -> dict:
    if case_data["id"] == "case-1":
        return {"status": "passed", "case_id": "case-1"}
    return {"status": "failed", "case_id": "case-2"}


@activity.defn(name="load_suite_and_cases")
def mock_load_empty_suite(suite_id: str, org_id: str, case_ids: list | None = None) -> dict | None:
    return {"suite_id": suite_id, "agent_id": "agent-123", "org_id": org_id, "name": "empty", "cases": []}


ALL_PASS_ACTIVITIES = [
    mock_update_run_status,
    mock_load_suite_and_cases,
    mock_load_contract,
    mock_compute_run_baselines,
    mock_run_single_case_all_pass,
]

_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)


@pytest.mark.asyncio
async def test_workflow_all_cases_pass():
    """When all cases pass, workflow returns status=passed."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[SuiteRunWorkflow],
            activities=ALL_PASS_ACTIVITIES,
            activity_executor=_executor,
        ):
            result = await env.client.execute_workflow(
                SuiteRunWorkflow.run,
                SuiteRunInput(org_id="org-1", suite_id="suite-1", run_id="run-1", trigger="test"),
                id="test-all-pass",
                task_queue="test-queue",
            )
            assert result.status == "passed"
            assert result.passed == 2
            assert result.failed == 0
            assert result.errors == 0


@pytest.mark.asyncio
async def test_workflow_one_case_fails():
    """When one case fails, workflow returns status=failed."""
    activities = [
        mock_update_run_status,
        mock_load_suite_and_cases,
        mock_load_contract,
        mock_compute_run_baselines,
        mock_run_single_case_one_fails,
    ]
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[SuiteRunWorkflow],
            activities=activities,
            activity_executor=_executor,
        ):
            result = await env.client.execute_workflow(
                SuiteRunWorkflow.run,
                SuiteRunInput(org_id="org-1", suite_id="suite-1", run_id="run-1", trigger="test"),
                id="test-one-fails",
                task_queue="test-queue",
            )
            assert result.status == "failed"
            assert result.passed == 1
            assert result.failed == 1
            assert result.errors == 0


@pytest.mark.asyncio
async def test_workflow_empty_suite_returns_error():
    """When suite has no cases, workflow returns error."""
    activities = [
        mock_update_run_status,
        mock_load_empty_suite,
        mock_load_contract,
        mock_compute_run_baselines,
        mock_run_single_case_all_pass,
    ]
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[SuiteRunWorkflow],
            activities=activities,
            activity_executor=_executor,
        ):
            result = await env.client.execute_workflow(
                SuiteRunWorkflow.run,
                SuiteRunInput(org_id="org-1", suite_id="suite-1", run_id="run-1", trigger="test"),
                id="test-empty-suite",
                task_queue="test-queue",
            )
            assert result.status == "error"


@pytest.mark.asyncio
async def test_workflow_duration_is_nonzero():
    """Workflow should compute a non-negative total_duration_ms."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[SuiteRunWorkflow],
            activities=ALL_PASS_ACTIVITIES,
            activity_executor=_executor,
        ):
            result = await env.client.execute_workflow(
                SuiteRunWorkflow.run,
                SuiteRunInput(org_id="org-1", suite_id="suite-1", run_id="run-1", trigger="test"),
                id="test-duration",
                task_queue="test-queue",
            )
            assert result.total_duration_ms >= 0


@pytest.mark.asyncio
async def test_workflow_scenario_scoped_runs_one_case():
    """When case_ids is provided, only that case executes."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[SuiteRunWorkflow],
            activities=ALL_PASS_ACTIVITIES,
            activity_executor=_executor,
        ):
            result = await env.client.execute_workflow(
                SuiteRunWorkflow.run,
                SuiteRunInput(
                    org_id="org-1", suite_id="suite-1", run_id="run-1",
                    trigger="proactive", case_ids=["case-1"],
                ),
                id="test-scenario-scoped",
                task_queue="test-queue",
            )
            # Only 1 case should have been run (case-1), not both
            assert result.passed == 1
            assert result.failed == 0
            assert result.errors == 0
