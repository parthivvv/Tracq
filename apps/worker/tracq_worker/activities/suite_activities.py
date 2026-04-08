"""Suite run activities — the actual work units for Temporal workflows.

Each activity is a standalone function that:
- Uses sync DB access (Temporal runs sync def activities in thread pool)
- Is idempotent (uses upsert keyed on run_id+case_id for safe retries)
- Is independently testable

IMPORTANT: Activities that do blocking I/O (DB, HTTP, LLM) MUST be
regular `def` functions, NOT `async def`. Temporal automatically runs
sync activities in a thread executor. Async activities would block
the worker event loop.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker
from temporalio import activity

from tracq_worker.config import get_worker_settings

logger = logging.getLogger("tracq.worker.activities")

_engine = None
_session_factory = None


def _get_session() -> Session:
    """Get a sync DB session for worker activities."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_worker_settings()
        _engine = create_engine(settings.database_url_sync, pool_size=5, max_overflow=2)
        _session_factory = sessionmaker(bind=_engine)
    return _session_factory()


@activity.defn
def load_suite_and_cases(
    suite_id: str,
    org_id: str,
    case_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Load a test suite and its cases from Postgres.

    If case_ids is provided, only load those specific cases (scenario-scoped run).
    Otherwise load all cases in the suite.
    """
    from app.models.test_suite import TestCase, TestSuite

    session = _get_session()
    try:
        suite = session.get(TestSuite, UUID(suite_id))
        if not suite or str(suite.org_id) != org_id:
            return None

        if case_ids:
            # Scenario-scoped: load only the requested cases
            cases = list(
                session.execute(
                    select(TestCase).where(
                        TestCase.suite_id == UUID(suite_id),
                        TestCase.id.in_([UUID(cid) for cid in case_ids]),
                    )
                )
                .scalars()
                .all()
            )
        else:
            # Full suite run
            cases = list(
                session.execute(
                    select(TestCase).where(TestCase.suite_id == UUID(suite_id))
                )
                .scalars()
                .all()
            )

        return {
            "suite_id": str(suite.id),
            "agent_id": str(suite.agent_id),
            "org_id": str(suite.org_id),
            "name": suite.name,
            "cases": [
                {
                    "id": str(c.id),
                    "name": c.name,
                    "captured_state": c.captured_state,
                    "assertions": c.assertions,
                    "chaos_config": c.chaos_config,
                }
                for c in cases
            ],
        }
    finally:
        session.close()


@activity.defn
def load_contract(org_id: str, agent_id: str) -> dict[str, Any] | None:
    """Load the enforced (or promoted) contract for an agent."""
    from app.models.contract import AgentContract, ContractStatus

    session = _get_session()
    try:
        for status in [ContractStatus.ENFORCED, ContractStatus.PROMOTED]:
            result = session.execute(
                select(AgentContract)
                .where(
                    AgentContract.org_id == UUID(org_id),
                    AgentContract.agent_id == UUID(agent_id),
                    AgentContract.status == status,
                )
                .order_by(AgentContract.version.desc())
                .limit(1)
            )
            contract = result.scalar_one_or_none()
            if contract and contract.parsed:
                return contract.parsed

        return None
    except Exception:
        logger.warning("Contract loading failed", exc_info=True)
        return None
    finally:
        session.close()


@activity.defn
def compute_run_baselines(org_id: str, agent_id: str) -> dict[str, Any] | None:
    """Compute statistical baselines from ClickHouse. Called ONCE per suite run."""
    try:
        from app.services.simulation.assertion_engine import compute_baselines

        baselines = compute_baselines(UUID(org_id), UUID(agent_id))
        if baselines.trace_count == 0:
            return None

        return {
            "trace_count": baselines.trace_count,
            "success_rate": baselines.success_rate,
            "success_rate_ci_low": baselines.success_rate_ci_low,
            "success_rate_ci_high": baselines.success_rate_ci_high,
            "cost_mean": baselines.cost.mean,
            "cost_stddev": baselines.cost.stddev,
            "cost_p95": baselines.cost.p95,
            "duration_mean": baselines.duration.mean,
            "duration_stddev": baselines.duration.stddev,
            "duration_p95": baselines.duration.p95,
        }
    except Exception:
        logger.warning("Baseline computation failed", exc_info=True)
        return None


@activity.defn
def run_single_case(
    run_id: str,
    case_data: dict[str, Any],
    contract_data: dict[str, Any] | None,
    baselines_data: dict[str, Any] | None,
) -> dict[str, Any]:
    """Run a single test case: simulate + evaluate + store result.

    IDEMPOTENT: Uses upsert (INSERT ON CONFLICT UPDATE) keyed on
    unique constraint uq_test_result_run_case(run_id, case_id).
    Safe to retry — overwrites previous result on conflict.
    """
    from app.models.test_suite import TestResult, TestResultStatus
    from app.services.simulation.engine import run_simulation
    from app.services.simulation.types import AgentContext, SimulationConfig

    session = _get_session()
    start = time.monotonic()
    case_id = case_data["id"]

    try:
        state = case_data["captured_state"]
        context = AgentContext(
            system_prompt=state.get("system_prompt", ""),
            tool_definitions=state.get("tool_definitions", []),
            initial_user_message=(
                state.get("full_input") or state.get("input_preview", "")
            ),
            expected_trajectory=state.get("tool_call_sequence", []),
            expected_final_output=(
                state.get("full_output") or state.get("output_preview", "")
            ),
        )

        fault_specs = _build_fault_specs(case_data.get("chaos_config", {}))

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        config = SimulationConfig(
            provider="anthropic",
            model="claude-sonnet-4-20250514",
            api_key=api_key,
            temperature=0.0,
        )

        sim_result = run_simulation(
            context=context,
            config=config,
            fault_specs=fault_specs if fault_specs else None,
        )

        # Build contract object if available
        agent_contract = None
        if contract_data:
            try:
                from tracq_contracts.schema import AgentContract
                agent_contract = AgentContract(**contract_data)
            except Exception:
                pass

        # Rebuild baselines object if available
        baselines_obj = None
        if baselines_data:
            try:
                from app.services.simulation.assertion_engine import AgentBaselines, DistributionStats
                baselines_obj = AgentBaselines(
                    trace_count=baselines_data["trace_count"],
                    success_rate=baselines_data["success_rate"],
                    success_rate_ci_low=baselines_data["success_rate_ci_low"],
                    success_rate_ci_high=baselines_data["success_rate_ci_high"],
                    cost=DistributionStats(
                        mean=baselines_data["cost_mean"],
                        stddev=baselines_data["cost_stddev"],
                        p95=baselines_data["cost_p95"],
                    ),
                    duration=DistributionStats(
                        mean=baselines_data["duration_mean"],
                        stddev=baselines_data["duration_stddev"],
                        p95=baselines_data["duration_p95"],
                    ),
                )
            except Exception:
                pass

        # Evaluate — respect FF_VERIFIER_REGISTRY flag
        from app.feature_flags import FeatureFlags

        if FeatureFlags.use_verifier_registry():
            from app.services.verifiers import VerifierContext, build_default_registry

            registry = build_default_registry()
            ctx = VerifierContext(
                simulation_result=sim_result,
                case_assertions=case_data.get("assertions", []),
                contract=agent_contract,
                baselines=baselines_obj,
            )
            verifier_outputs = registry.run_all(ctx)
            assertion_results: list[dict[str, Any]] = []
            for vo in verifier_outputs:
                assertion_results.extend(vo.assertions)

            # Persist individual VerifierResult rows for audit/analysis
            _persist_verifier_results(session, run_id, case_id, verifier_outputs)
        else:
            from app.services.test_service import _evaluate_full

            assertion_results = _evaluate_full(
                sim_result,
                case_data.get("assertions", []),
                contract=agent_contract,
                baselines=baselines_obj,
            )

        all_passed = all(
            a["passed"]
            for a in assertion_results
            if a.get("severity") in ("error", "critical")
        )
        res_status = TestResultStatus.PASSED if all_passed else TestResultStatus.FAILED
        duration_ms = sim_result.total_duration_ms
        replay_log = sim_result.to_dict()["steps"]

        # IDEMPOTENT UPSERT: overwrite on retry instead of duplicating
        _upsert_test_result(
            session, run_id, case_id, res_status, duration_ms,
            assertion_results, replay_log, "",
        )

        return {"status": res_status.value, "case_id": case_id}

    except Exception as e:
        from app.models.test_suite import TestResultStatus

        error_duration = int((time.monotonic() - start) * 1000)
        _upsert_test_result(
            session, run_id, case_id, TestResultStatus.ERROR, error_duration,
            [], [], str(e)[:1000],
        )
        return {"status": "error", "case_id": case_id, "error": str(e)[:500]}

    finally:
        session.close()


@activity.defn
def update_run_status(
    run_id: str,
    status: str,
    passed: int = 0,
    failed: int = 0,
    errors: int = 0,
    duration_ms: int = 0,
) -> None:
    """Update a TestRun's status in Postgres. Idempotent — overwrites."""
    from app.models.test_suite import TestRun, TestRunStatus

    session = _get_session()
    try:
        run = session.get(TestRun, UUID(run_id))
        if not run:
            return

        run.status = TestRunStatus(status)
        run.passed = passed
        run.failed = failed
        run.errors = errors
        if duration_ms > 0:
            run.duration_ms = duration_ms
        run.results_summary = {
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "total": passed + failed + errors,
        }
        session.commit()

        # Publish live event after commit (best-effort)
        if status == "running":
            try:
                from app.services.live_activity import build_event, publish_live_event_sync

                event = build_event(
                    type="run_started",
                    org_id=str(run.org_id),
                    entity_kind="test_run",
                    entity_id=run_id,
                    title=f"Run {run_id[:8]} started",
                    summary=f"trigger={run.trigger}",
                    status="running",
                    severity="info",
                    run_id=run_id,
                )
                publish_live_event_sync(event)
            except Exception:
                pass

        if status in ("passed", "failed", "error"):
            try:
                from app.services.live_activity import build_event, publish_live_event_sync

                severity = "info" if status == "passed" else "error"
                event = build_event(
                    type="run_completed",
                    org_id=str(run.org_id),
                    entity_kind="test_run",
                    entity_id=run_id,
                    title=f"Run {run_id[:8]} {status}",
                    summary=f"{passed}P/{failed}F/{errors}E",
                    status=status,
                    severity=severity,
                    run_id=run_id,
                )
                publish_live_event_sync(event)
            except Exception:
                pass  # Best-effort
    finally:
        session.close()


def _upsert_test_result(
    session: Session,
    run_id: str,
    case_id: str,
    status: Any,
    duration_ms: int,
    assertion_results: list,
    replay_log: list,
    error_message: str,
) -> None:
    """Upsert a TestResult row. Safe for Temporal retries."""
    from app.models.test_suite import TestResult

    stmt = pg_insert(TestResult).values(
        run_id=UUID(run_id),
        case_id=UUID(case_id),
        status=status,
        duration_ms=duration_ms,
        assertion_results=assertion_results,
        replay_log=replay_log,
        error_message=error_message,
    ).on_conflict_do_update(
        constraint="uq_test_result_run_case",
        set_={
            "status": status,
            "duration_ms": duration_ms,
            "assertion_results": assertion_results,
            "replay_log": replay_log,
            "error_message": error_message,
        },
    )
    session.execute(stmt)
    session.commit()


def _persist_verifier_results(
    session: Session,
    run_id: str,
    case_id: str,
    verifier_outputs: list,
) -> None:
    """Persist individual VerifierResult rows for each verifier output."""
    from app.models.verifier_result import VerifierResult, VerifierVerdict

    try:
        for vo in verifier_outputs:
            verdict_map = {
                "pass": VerifierVerdict.PASS,
                "fail": VerifierVerdict.FAIL,
                "warn": VerifierVerdict.WARN,
                "error": VerifierVerdict.ERROR,
                "skip": VerifierVerdict.SKIP,
            }
            session.add(
                VerifierResult(
                    run_id=UUID(run_id),
                    case_id=UUID(case_id),
                    verifier_name=vo.verifier_name,
                    verifier_version=vo.verifier_version,
                    verdict=verdict_map.get(vo.verdict, VerifierVerdict.ERROR),
                    confidence=vo.confidence,
                    severity=vo.severity,
                    detail={"assertions": vo.assertions},
                    duration_ms=vo.duration_ms,
                )
            )
        session.commit()
    except Exception:
        logger.warning("Failed to persist VerifierResults", exc_info=True)


def _build_fault_specs(chaos_config: dict) -> list:
    """Convert chaos_config to FaultSpec list."""
    from app.services.simulation.types import FaultSpec, FaultType

    specs = []
    for key in ("targeted_faults", "fault_specs"):
        for f in chaos_config.get(key, []):
            try:
                specs.append(
                    FaultSpec(
                        step=f.get("step", 0),
                        fault_type=FaultType(f["fault_type"]),
                        parameters=f.get("parameters", {}),
                        tool_name=f.get("tool_name"),
                    )
                )
            except (KeyError, ValueError):
                continue
        if specs:
            return specs

    for scenario in chaos_config.get("world_model_scenarios", []):
        for f in scenario.get("fault_specs", []):
            try:
                specs.append(
                    FaultSpec(
                        step=f.get("step", 0),
                        fault_type=FaultType(f["fault_type"]),
                        parameters=f.get("parameters", {}),
                        tool_name=f.get("tool_name"),
                    )
                )
            except (KeyError, ValueError):
                continue
        if specs:
            return specs

    return specs
