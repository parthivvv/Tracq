"""SuiteRunWorkflow — durable test suite execution.

Orchestrates the full lifecycle of a test suite run:
1. Mark run as RUNNING
2. Load suite, cases, and contract
3. Compute baselines ONCE for the entire run
4. Execute each test case as a separate activity
5. Aggregate results and finalize

This replaces the fire-and-forget asyncio.create_task() dispatch
that previously ran suite executions from the API process.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy


@dataclass
class SuiteRunInput:
    """Input to the SuiteRunWorkflow."""

    org_id: str
    suite_id: str
    run_id: str
    trigger: str
    case_ids: list[str] | None = None  # If set, run only these cases


@dataclass
class SuiteRunOutput:
    """Output from the SuiteRunWorkflow."""

    status: str  # "passed" | "failed" | "error"
    passed: int
    failed: int
    errors: int
    total_duration_ms: int


@workflow.defn
class SuiteRunWorkflow:
    """Durable test suite execution workflow.

    Every step is an activity — if the worker crashes mid-run,
    Temporal resumes from the last completed activity.
    """

    @workflow.run
    async def run(self, input: SuiteRunInput) -> SuiteRunOutput:
        workflow_start = workflow.now()

        # 1. Mark run as RUNNING
        await workflow.execute_activity(
            "update_run_status",
            args=[input.run_id, "running", 0, 0, 0],
            start_to_close_timeout=timedelta(seconds=10),
        )

        # 2. Load suite + cases (optionally filtered by case_ids)
        suite_data = await workflow.execute_activity(
            "load_suite_and_cases",
            args=[input.suite_id, input.org_id, input.case_ids],
            start_to_close_timeout=timedelta(seconds=30),
        )

        if not suite_data or not suite_data.get("cases"):
            await workflow.execute_activity(
                "update_run_status",
                args=[input.run_id, "error", 0, 0, 0],
                start_to_close_timeout=timedelta(seconds=10),
            )
            return SuiteRunOutput(status="error", passed=0, failed=0, errors=0, total_duration_ms=0)

        # 3. Load enforced contract (may be None)
        contract_data = await workflow.execute_activity(
            "load_contract",
            args=[input.org_id, suite_data["agent_id"]],
            start_to_close_timeout=timedelta(seconds=15),
        )

        # 4. Compute baselines ONCE for the whole run
        baselines_data = await workflow.execute_activity(
            "compute_run_baselines",
            args=[input.org_id, suite_data["agent_id"]],
            start_to_close_timeout=timedelta(seconds=30),
        )

        # 5. Execute each case (sequential for now, parallel in Stage 2)
        passed = 0
        failed = 0
        errors = 0

        for case_data in suite_data["cases"]:
            case_result = await workflow.execute_activity(
                "run_single_case",
                args=[input.run_id, case_data, contract_data, baselines_data],
                start_to_close_timeout=timedelta(minutes=5),
                retry_policy=RetryPolicy(
                    maximum_attempts=2,
                    initial_interval=timedelta(seconds=5),
                ),
            )

            status = case_result.get("status", "error")
            if status == "passed":
                passed += 1
            elif status == "failed":
                failed += 1
            else:
                errors += 1

        # 6. Finalize run — compute duration first, then persist
        final_status = "passed" if failed == 0 and errors == 0 else "failed"
        total_duration = int((workflow.now() - workflow_start).total_seconds() * 1000)

        await workflow.execute_activity(
            "update_run_status",
            args=[input.run_id, final_status, passed, failed, errors, total_duration],
            start_to_close_timeout=timedelta(seconds=10),
        )

        return SuiteRunOutput(
            status=final_status,
            passed=passed,
            failed=failed,
            errors=errors,
            total_duration_ms=total_duration,
        )
