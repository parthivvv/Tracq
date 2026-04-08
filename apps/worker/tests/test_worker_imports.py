"""Worker boot/import tests.

These prove the package boundary is real: tracq_worker can import
its own modules AND the API's app.models/app.services without
namespace collision.

These tests do NOT require Temporal, Postgres, or any external service.
They only verify that Python can resolve the imports.
"""

from __future__ import annotations


def test_worker_own_modules_import():
    """Worker can import its own tracq_worker.* modules."""
    from tracq_worker.config import get_worker_settings
    from tracq_worker.workflows.suite_run import SuiteRunWorkflow

    assert get_worker_settings is not None
    assert SuiteRunWorkflow is not None


def test_worker_can_import_api_models():
    """Worker can import API-side models via the installed tracq-api package."""
    from app.models.test_suite import TestCase, TestResult, TestRun, TestSuite

    assert TestSuite is not None
    assert TestCase is not None
    assert TestRun is not None
    assert TestResult is not None


def test_worker_can_import_api_services():
    """Worker can import API-side services."""
    from app.services.verifiers import VerifierRegistry, build_default_registry

    assert VerifierRegistry is not None
    assert build_default_registry is not None


def test_worker_can_import_simulation_types():
    """Worker can import simulation types used in activities."""
    from app.services.simulation.types import AgentContext, FaultSpec, SimulationConfig

    assert AgentContext is not None
    assert FaultSpec is not None
    assert SimulationConfig is not None


def test_worker_can_import_feature_flags():
    """Worker can import feature flags from the API package."""
    from app.feature_flags import FeatureFlags

    assert FeatureFlags is not None
    assert FeatureFlags.use_temporal_workflow() is False
    assert FeatureFlags.use_verifier_registry() is False


def test_worker_can_import_contracts():
    """Worker can import the contracts package."""
    from tracq_contracts.schema import AgentContract

    assert AgentContract is not None


def test_suite_activity_functions_importable():
    """All suite activity functions can be imported."""
    from tracq_worker.activities.suite_activities import (
        compute_run_baselines,
        load_contract,
        load_suite_and_cases,
        run_single_case,
        update_run_status,
    )

    assert load_suite_and_cases is not None
    assert load_contract is not None
    assert compute_run_baselines is not None
    assert run_single_case is not None
    assert update_run_status is not None


def test_cp4_activity_functions_importable():
    """Checkpoint 4 activity functions can be imported."""
    from tracq_worker.activities.change_intelligence_activities import (
        build_gate_decision_activity,
        mark_change_set_decided,
        persist_gate_decision,
        publish_gate_check,
        upsert_gate_issue_records,
    )

    assert build_gate_decision_activity is not None
    assert mark_change_set_decided is not None
    assert persist_gate_decision is not None
    assert publish_gate_check is not None
    assert upsert_gate_issue_records is not None


def test_ci_activity_functions_importable():
    """All change intelligence activity functions can be imported."""
    from tracq_worker.activities.change_intelligence_activities import (
        build_and_persist_run_plan,
        create_test_runs_for_plan,
        fetch_and_classify_pr_files,
        finalize_run_plan,
        load_change_set_context,
        mark_change_set_errored,
        persist_classification,
    )

    assert load_change_set_context is not None
    assert fetch_and_classify_pr_files is not None
    assert persist_classification is not None
    assert build_and_persist_run_plan is not None
    assert create_test_runs_for_plan is not None
    assert finalize_run_plan is not None
    assert mark_change_set_errored is not None


def test_ci_workflow_importable():
    """ChangeIntelligenceWorkflow can be imported."""
    from tracq_worker.workflows.change_intelligence import ChangeIntelligenceWorkflow

    assert ChangeIntelligenceWorkflow is not None


def test_activities_are_sync_not_async():
    """Activities must be regular functions, not coroutines.

    Temporal runs sync activities in a thread pool automatically.
    Async activities would block the worker event loop on DB/LLM calls.
    """
    import asyncio

    from tracq_worker.activities.change_intelligence_activities import (
        build_and_persist_run_plan,
        create_test_runs_for_plan,
        fetch_and_classify_pr_files,
        finalize_run_plan,
        load_change_set_context,
        mark_change_set_errored,
        persist_classification,
    )
    from tracq_worker.activities.suite_activities import (
        compute_run_baselines,
        load_contract,
        load_suite_and_cases,
        run_single_case,
        update_run_status,
    )

    all_activities = [
        load_suite_and_cases, load_contract, compute_run_baselines,
        run_single_case, update_run_status,
        load_change_set_context, fetch_and_classify_pr_files,
        persist_classification, build_and_persist_run_plan,
        create_test_runs_for_plan, finalize_run_plan, mark_change_set_errored,
    ]

    for fn in all_activities:
        assert not asyncio.iscoroutinefunction(fn), (
            f"{fn.__name__} is async but must be sync for blocking I/O"
        )


def test_no_app_namespace_collision():
    """The worker's tracq_worker package does not shadow the API's app package."""
    import tracq_worker
    import app

    assert tracq_worker.__name__ == "tracq_worker"
    assert app.__name__ == "app"
    assert tracq_worker.__file__ != app.__file__


def test_ci_task_queue_config():
    """Worker config exposes both suite and CI task queues."""
    from tracq_worker.config import get_worker_settings

    settings = get_worker_settings()
    assert settings.task_queue == "tracq-suite-runs"
    assert settings.ci_task_queue == "tracq-change-intelligence"
