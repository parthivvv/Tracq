"""Tracq Temporal worker entrypoint.

Registers all workflows and activities, then starts two workers:
- Suite-run worker: listens on the suite-run queue
- Change-intelligence worker: listens on the CI queue

Both workers share the same Temporal client and run concurrently
via asyncio.gather.

Usage:
    cd apps/worker
    PYTHONPATH=. python -m tracq_worker.worker
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import sys

from dotenv import load_dotenv
from temporalio.client import Client
from temporalio.worker import Worker

from tracq_worker.activities.change_intelligence_activities import (
    build_and_persist_run_plan,
    build_gate_decision_activity,
    create_test_runs_for_plan,
    fetch_and_classify_pr_files,
    finalize_run_plan,
    load_change_set_context,
    mark_change_set_decided,
    mark_change_set_errored,
    persist_classification,
    persist_gate_decision,
    publish_gate_check,
    set_run_plan_workflow_id,
    upsert_gate_issue_records,
)
from tracq_worker.activities.suite_activities import (
    compute_run_baselines,
    load_contract,
    load_suite_and_cases,
    run_single_case,
    update_run_status,
)
from tracq_worker.config import get_worker_settings
from tracq_worker.workflows.change_intelligence import ChangeIntelligenceWorkflow
from tracq_worker.workflows.suite_run import SuiteRunWorkflow

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("tracq.worker")


async def main() -> None:
    load_dotenv()
    settings = get_worker_settings()

    logger.info(
        "Connecting to Temporal at %s (suite queue: %s, CI queue: %s)",
        settings.temporal_address,
        settings.task_queue,
        settings.ci_task_queue,
    )
    client = await Client.connect(settings.temporal_address)

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=10)

    # Suite-run worker — existing behavior
    suite_worker = Worker(
        client,
        task_queue=settings.task_queue,
        workflows=[SuiteRunWorkflow],
        activities=[
            load_suite_and_cases,
            load_contract,
            compute_run_baselines,
            run_single_case,
            update_run_status,
        ],
        activity_executor=executor,
    )

    # Change-intelligence worker — new in Checkpoint 3
    ci_worker = Worker(
        client,
        task_queue=settings.ci_task_queue,
        workflows=[ChangeIntelligenceWorkflow],
        activities=[
            load_change_set_context,
            fetch_and_classify_pr_files,
            persist_classification,
            build_and_persist_run_plan,
            create_test_runs_for_plan,
            set_run_plan_workflow_id,
            finalize_run_plan,
            mark_change_set_errored,
            mark_change_set_decided,
            build_gate_decision_activity,
            persist_gate_decision,
            publish_gate_check,
            upsert_gate_issue_records,
        ],
        activity_executor=executor,
    )

    logger.info("Workers started. Listening on both queues...")
    await asyncio.gather(suite_worker.run(), ci_worker.run())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker shutting down")
        sys.exit(0)
