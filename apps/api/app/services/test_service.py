from __future__ import annotations

import logging
import os
import time
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import NotFoundError
from app.models.test_suite import TestCaseSource, TestResultStatus, TestRunStatus
from app.repositories.test_repo import TestRepository
from app.services.simulation.assertion_engine import (
    AssertionResult,
    compute_baselines,
    evaluate_simulation,
)
from app.services.simulation.contract_validator import validate_simulation, violations_to_assertions
from app.services.simulation.engine import run_simulation
from app.services.simulation.types import (
    AgentContext,
    FaultSpec,
    FaultType,
    SimulationConfig,
    SimulationResult,
)
from app.services.traceforge import compile_test_from_trace, detect_regression_candidates

logger = logging.getLogger(__name__)


def _evaluate_full(
    result: SimulationResult,
    case_assertions: list[dict],
    org_id: UUID | None = None,
    agent_id: UUID | None = None,
    contract: object | None = None,
    baselines: object | None = None,
) -> list[dict]:
    """Three-layer verdict evaluation.

    Layer 1: Deterministic contract checks (if contract exists)
    Layer 2: Statistical baselines from ClickHouse (pre-computed per run, passed in)
    Layer 3: Simulation-level assertions (completion, faults, consistency)
    Layer 4: Case-specific stored assertions (cost, duration, tool sequence, output, status, steps)
    """
    all_assertions: list[AssertionResult] = []

    # Layer 1: Contract enforcement (deterministic, fast)
    if contract:
        try:
            violations = validate_simulation(result, contract)
            contract_assertions = violations_to_assertions(violations)
            for ca in contract_assertions:
                all_assertions.append(
                    AssertionResult(
                        name=ca["name"],
                        passed=ca["passed"],
                        description=ca["description"],
                        expected=ca["expected"],
                        actual=ca["actual"],
                        severity=ca["severity"],
                    )
                )
        except Exception:
            logger.warning("Contract validation failed, skipping", exc_info=True)

    # Layer 2: Statistical baselines (pre-computed once per run, not per case)
    if baselines is None and org_id and agent_id:
        try:
            baselines = compute_baselines(org_id, agent_id)
        except Exception:
            logger.warning("Baseline computation failed, skipping", exc_info=True)

    # Layer 3: Simulation assertions (with baselines if available)
    sim_assertions = evaluate_simulation(result, baselines)
    all_assertions.extend(sim_assertions)

    # Layer 4: Case-specific stored assertions from traceforge
    for stored in case_assertions:
        atype = stored.get("type", "")

        if atype == "max_cost":
            max_usd = stored.get("max_usd", 0)
            if max_usd > 0:
                all_assertions.append(
                    AssertionResult(
                        name="case_max_cost",
                        passed=result.total_cost_usd <= max_usd,
                        description=stored.get("description", f"Cost <= ${max_usd}"),
                        expected=f"<= ${max_usd:.4f}",
                        actual=f"${result.total_cost_usd:.4f}",
                        severity="warning",
                    )
                )

        elif atype == "max_duration":
            max_ms = stored.get("max_ms", 0)
            if max_ms > 0:
                all_assertions.append(
                    AssertionResult(
                        name="case_max_duration",
                        passed=result.total_duration_ms <= max_ms,
                        description=stored.get("description", f"Duration <= {max_ms}ms"),
                        expected=f"<= {max_ms}ms",
                        actual=f"{result.total_duration_ms}ms",
                        severity="warning",
                    )
                )

        elif atype == "tool_sequence":
            expected_tools = stored.get("expected_tools", [])
            mode = stored.get("mode", "ordered")
            actual_tools = [
                s.tool_name
                for s in result.steps
                if s.action == "tool_use" and s.tool_name
            ]

            if mode == "ordered":
                passed = actual_tools == expected_tools
            else:
                passed = set(expected_tools).issubset(set(actual_tools))

            all_assertions.append(
                AssertionResult(
                    name="case_tool_sequence",
                    passed=passed,
                    description=stored.get("description", "Tool sequence check"),
                    expected=", ".join(expected_tools),
                    actual=", ".join(actual_tools),
                    severity="error",
                )
            )

        elif atype == "output_similarity":
            expected_output = stored.get("expected_output", "")
            min_sim = stored.get("min_similarity", 0.6)
            actual_output = result.final_output or ""

            # Simple word-overlap similarity (no external deps needed)
            similarity = _word_overlap_similarity(expected_output, actual_output)
            all_assertions.append(
                AssertionResult(
                    name="case_output_similarity",
                    passed=similarity >= min_sim,
                    description=stored.get(
                        "description",
                        f"Output must be >= {min_sim:.0%} similar to expected",
                    ),
                    expected=f">= {min_sim:.0%} similarity",
                    actual=f"{similarity:.0%} similarity ({len(actual_output)} chars)",
                    severity="error",
                )
            )

        elif atype == "status":
            expected_status = stored.get("expected", "ok")
            actual_status = "ok" if result.completed and not result.error else "error"
            all_assertions.append(
                AssertionResult(
                    name="case_status",
                    passed=(actual_status == expected_status),
                    description=stored.get("description", f"Expected status={expected_status}"),
                    expected=expected_status,
                    actual=actual_status,
                    severity="error",
                )
            )

        elif atype == "max_steps":
            max_steps = stored.get("max", 0)
            if max_steps > 0:
                actual_steps = len(result.steps)
                all_assertions.append(
                    AssertionResult(
                        name="case_max_steps",
                        passed=actual_steps <= max_steps,
                        description=stored.get("description", f"Steps <= {max_steps}"),
                        expected=f"<= {max_steps}",
                        actual=f"{actual_steps}",
                        severity="warning",
                    )
                )

        elif atype == "no_tool_errors":
            tool_errors = [
                s for s in result.steps
                if s.action == "tool_use"
                and s.tool_status_code is not None
                and s.tool_status_code >= 400
                and not s.was_faulted  # Don't count injected faults
            ]
            all_assertions.append(
                AssertionResult(
                    name="case_no_tool_errors",
                    passed=len(tool_errors) == 0,
                    description=stored.get("description", "No tool errors"),
                    expected="0 tool errors",
                    actual=f"{len(tool_errors)} tool errors",
                    severity="error",
                )
            )

    return [
        {
            "name": a.name,
            "passed": a.passed,
            "description": a.description,
            "expected": a.expected,
            "actual": a.actual,
            "severity": a.severity,
        }
        for a in all_assertions
    ]


def _word_overlap_similarity(a: str, b: str) -> float:
    """Simple word-overlap similarity. No external deps."""
    if not a or not b:
        return 0.0
    words_a = set(a.lower().split())
    words_b = set(b.lower().split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union) if union else 0.0


def _persist_verifier_results_sync(
    run_id: UUID,
    case_id: UUID,
    verifier_outputs: list,
    session: object,
) -> None:
    """Persist VerifierResult rows to Postgres (sync session)."""
    from app.models.verifier_result import VerifierResult, VerifierVerdict

    try:
        verdict_map = {
            "pass": VerifierVerdict.PASS,
            "fail": VerifierVerdict.FAIL,
            "warn": VerifierVerdict.WARN,
            "error": VerifierVerdict.ERROR,
            "skip": VerifierVerdict.SKIP,
        }
        for vo in verifier_outputs:
            session.add(
                VerifierResult(
                    run_id=run_id,
                    case_id=case_id,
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


class TestService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.tests = TestRepository(db)

    async def _persist_verifier_results_async(
        self,
        run_id: UUID,
        case_id: UUID,
        verifier_outputs: list,
    ) -> None:
        """Persist VerifierResult rows using async session."""
        from app.models.verifier_result import VerifierResult, VerifierVerdict

        try:
            verdict_map = {
                "pass": VerifierVerdict.PASS,
                "fail": VerifierVerdict.FAIL,
                "warn": VerifierVerdict.WARN,
                "error": VerifierVerdict.ERROR,
                "skip": VerifierVerdict.SKIP,
            }
            for vo in verifier_outputs:
                self.db.add(
                    VerifierResult(
                        run_id=run_id,
                        case_id=case_id,
                        verifier_name=vo.verifier_name,
                        verifier_version=vo.verifier_version,
                        verdict=verdict_map.get(vo.verdict, VerifierVerdict.ERROR),
                        confidence=vo.confidence,
                        severity=vo.severity,
                        detail={"assertions": vo.assertions},
                        duration_ms=vo.duration_ms,
                    )
                )
            await self.db.flush()
        except Exception:
            logger.warning("Failed to persist VerifierResults", exc_info=True)

    async def compile_from_trace(
        self,
        org_id: UUID,
        agent_id: UUID,
        trace_id: str,
    ) -> dict:
        compiled = compile_test_from_trace(org_id, trace_id)
        if "error" in compiled:
            raise NotFoundError("Trace", trace_id)

        suite = await self.tests.get_or_create_default_suite(org_id, agent_id)
        case = await self.tests.create_case(
            suite_id=suite.id,
            name=compiled["name"],
            description=compiled["description"],
            source=TestCaseSource.AUTO_FAILURE,
            source_trace_id=trace_id,
            captured_state=compiled["captured_state"],
            assertions=compiled["assertions"],
            chaos_config=compiled["chaos_config"],
        )
        return _case_response(case, suite.id)

    async def detect_candidates(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> list[dict]:
        return detect_regression_candidates(org_id, agent_id)

    async def list_suites(self, org_id: UUID) -> list[dict]:
        suites = await self.tests.list_suites(org_id)
        return [_suite_response(s) for s in suites]

    async def get_suite(self, org_id: UUID, suite_id: UUID) -> dict:
        suite = await self.tests.get_suite(suite_id, org_id)
        if not suite:
            raise NotFoundError("Test suite", str(suite_id))
        cases = await self.tests.list_cases(suite_id)
        resp = _suite_response(suite)
        resp["cases"] = [_case_response(c, suite_id) for c in cases]
        return resp

    async def create_pending_run(
        self,
        org_id: UUID,
        suite_id: UUID,
    ) -> object:
        """Create a test run in PENDING state. Does not execute."""
        suite = await self.tests.get_suite(suite_id, org_id)
        if not suite:
            raise NotFoundError("Test suite", str(suite_id))
        cases = await self.tests.list_cases(suite_id)
        if not cases:
            raise NotFoundError("No test cases in suite", str(suite_id))
        return await self.tests.create_run(suite_id, org_id, trigger="manual")

    def run_suite_sync(
        self,
        org_id: UUID,
        suite_id: UUID,
        run_id: str,
        case_ids: list[str] | None = None,
    ) -> None:
        """Execute a suite run synchronously (for thread pool / Celery).

        If case_ids is provided, only run those specific cases (scenario-scoped).
        """
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import (
            TestCase,
            TestResult,
            TestResultStatus,
            TestRun,
            TestRunStatus,
            TestSuite,
        )

        settings = get_settings()
        engine = create_engine(settings.database_url_sync, pool_size=2)
        make_session = sessionmaker(bind=engine)
        session = make_session()

        try:
            run = session.get(TestRun, UUID(run_id))
            if not run:
                return
            run.status = TestRunStatus.RUNNING
            session.commit()

            # Publish run_started live event (legacy path, best-effort)
            try:
                from app.services.live_activity import build_event, publish_live_event_sync

                publish_live_event_sync(build_event(
                    type="run_started",
                    org_id=str(org_id),
                    entity_kind="test_run",
                    entity_id=run_id,
                    title=f"Run {run_id[:8]} started",
                    summary=f"trigger={run.trigger}",
                    status="running",
                    severity="info",
                    run_id=run_id,
                ))
            except Exception:
                pass

            if case_ids:
                cases = list(
                    session.execute(
                        select(TestCase).where(
                            TestCase.suite_id == suite_id,
                            TestCase.id.in_([UUID(cid) for cid in case_ids]),
                        )
                    ).scalars().all()
                )
            else:
                cases = list(
                    session.execute(select(TestCase).where(TestCase.suite_id == suite_id))
                    .scalars()
                    .all()
                )

            api_key = os.environ.get("ANTHROPIC_API_KEY", "")
            config = SimulationConfig(
                provider="anthropic",
                model="claude-sonnet-4-20250514",
                api_key=api_key,
                temperature=0.0,
            )

            passed_count = 0
            failed_count = 0
            error_count = 0
            start = time.monotonic()

            # Look up agent_id from the suite for baselines
            suite_obj = session.get(TestSuite, suite_id)
            suite_agent_id = suite_obj.agent_id if suite_obj else None
            suite_org_id = suite_obj.org_id if suite_obj else None

            # Pre-compute baselines ONCE for the entire run (not per case)
            precomputed_baselines = None
            if suite_org_id and suite_agent_id:
                try:
                    precomputed_baselines = compute_baselines(suite_org_id, suite_agent_id)
                except Exception:
                    logger.warning("Baseline pre-computation failed", exc_info=True)

            # Try to load the agent's contract for enforcement
            agent_contract = None
            if suite_agent_id:
                try:
                    from app.models.contract import AgentContract as AgentContractDB

                    contract_row = session.execute(
                        select(AgentContractDB).where(
                            AgentContractDB.agent_id == suite_agent_id,
                            AgentContractDB.status.in_(["promoted", "enforced"]),
                        ).order_by(AgentContractDB.version.desc()).limit(1)
                    ).scalar_one_or_none()
                    if contract_row and contract_row.parsed:
                        from tracq_contracts.schema import AgentContract as ContractSchema
                        agent_contract = ContractSchema(**contract_row.parsed)
                except Exception:
                    logger.debug("Contract loading skipped", exc_info=True)

            for case in cases:
                try:
                    state = case.captured_state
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
                    fault_specs = _build_fault_specs(case.chaos_config)

                    result = run_simulation(
                        context=context,
                        config=config,
                        fault_specs=fault_specs if fault_specs else None,
                    )

                    # Verdict evaluation — verifier registry or legacy path
                    from app.feature_flags import FeatureFlags

                    if FeatureFlags.use_verifier_registry():
                        from app.services.verifiers import VerifierContext, build_default_registry

                        registry = build_default_registry()
                        ctx = VerifierContext(
                            simulation_result=result,
                            case_assertions=case.assertions or [],
                            org_id=suite_org_id,
                            agent_id=suite_agent_id,
                            contract=agent_contract,
                            baselines=precomputed_baselines,
                        )
                        verifier_outputs = registry.run_all(ctx)
                        assertion_results = []
                        for vo in verifier_outputs:
                            assertion_results.extend(vo.assertions)
                        _persist_verifier_results_sync(
                            UUID(run_id), case.id, verifier_outputs, session,
                        )
                    else:
                        assertion_results = _evaluate_full(
                            result,
                            case.assertions or [],
                            org_id=suite_org_id,
                            agent_id=suite_agent_id,
                            contract=agent_contract,
                            baselines=precomputed_baselines,
                        )

                    all_passed = all(
                        a["passed"]
                        for a in assertion_results
                        if a.get("severity") in ("error", "critical")
                    )
                    res_status = TestResultStatus.PASSED if all_passed else TestResultStatus.FAILED

                    session.add(
                        TestResult(
                            run_id=UUID(run_id),
                            case_id=case.id,
                            status=res_status,
                            duration_ms=result.total_duration_ms,
                            assertion_results=assertion_results,
                            replay_log=result.to_dict()["steps"],
                        )
                    )
                    session.commit()

                    if all_passed:
                        passed_count += 1
                    else:
                        failed_count += 1
                except Exception as e:
                    error_count += 1
                    session.add(
                        TestResult(
                            run_id=UUID(run_id),
                            case_id=case.id,
                            status=TestResultStatus.ERROR,
                            duration_ms=0,
                            assertion_results=[],
                            replay_log=[],
                            error_message=str(e),
                        )
                    )
                    session.commit()

            total_ms = int((time.monotonic() - start) * 1000)
            final_status = (
                TestRunStatus.PASSED
                if failed_count == 0 and error_count == 0
                else TestRunStatus.FAILED
            )
            run.status = final_status
            run.passed = passed_count
            run.failed = failed_count
            run.errors = error_count
            run.duration_ms = total_ms
            run.results_summary = {
                "total": len(cases),
                "passed": passed_count,
                "failed": failed_count,
                "errors": error_count,
            }
            session.commit()

            # Publish run_completed live event (legacy path, best-effort)
            try:
                from app.services.live_activity import build_event, publish_live_event_sync

                severity = "info" if final_status == TestRunStatus.PASSED else "error"
                publish_live_event_sync(build_event(
                    type="run_completed",
                    org_id=str(org_id),
                    entity_kind="test_run",
                    entity_id=run_id,
                    title=f"Run {run_id[:8]} {final_status.value}",
                    summary=f"{passed_count}P/{failed_count}F/{error_count}E",
                    status=final_status.value,
                    severity=severity,
                    run_id=run_id,
                ))
            except Exception:
                pass
        except Exception:
            session.rollback()
            logger.exception("Suite run failed for run %s", run_id)
            # Persist terminal ERROR status so the run doesn't stay stuck in RUNNING
            try:
                run = session.get(TestRun, UUID(run_id))
                if run and run.status == TestRunStatus.RUNNING:
                    run.status = TestRunStatus.ERROR
                    run.results_summary = {"error": "Unhandled execution failure"}
                    session.commit()

                    from app.services.live_activity import build_event, publish_live_event_sync
                    publish_live_event_sync(build_event(
                        type="run_completed",
                        org_id=str(org_id),
                        entity_kind="test_run",
                        entity_id=run_id,
                        title=f"Run {run_id[:8]} error",
                        summary="Unhandled execution failure",
                        status="error",
                        severity="error",
                        run_id=run_id,
                    ))
            except Exception:
                logger.warning("Failed to mark run %s as errored", run_id)
        finally:
            session.close()
            engine.dispose()

    async def run_suite(
        self,
        org_id: UUID,
        suite_id: UUID,
        trigger: str = "manual",
    ) -> dict:
        suite = await self.tests.get_suite(suite_id, org_id)
        if not suite:
            raise NotFoundError("Test suite", str(suite_id))

        cases = await self.tests.list_cases(suite_id)
        if not cases:
            raise NotFoundError("No test cases in suite", str(suite_id))

        run = await self.tests.create_run(suite_id, org_id, trigger)
        await self.tests.update_run(run, TestRunStatus.RUNNING)

        start = time.monotonic()
        passed_count = 0
        failed_count = 0
        error_count = 0

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        config = SimulationConfig(
            provider="anthropic",
            model="claude-sonnet-4-20250514",
            api_key=api_key,
            temperature=0.0,
        )

        # Load contract for enforcement (if promoted/enforced)
        agent_contract = None
        try:
            from app.repositories.contract_repo import ContractRepository

            contract_repo = ContractRepository(self.db)
            contract_row = await contract_repo.get_enforced_for_agent(org_id, suite.agent_id)
            if not contract_row:
                contract_row = await contract_repo.get_latest_for_agent(org_id, suite.agent_id)
            if contract_row and contract_row.parsed:
                from tracq_contracts.schema import AgentContract as ContractSchema
                agent_contract = ContractSchema(**contract_row.parsed)
        except Exception:
            logger.debug("Contract loading skipped", exc_info=True)

        # Pre-compute baselines ONCE for the entire run
        precomputed_baselines = None
        if suite.agent_id:
            try:
                precomputed_baselines = compute_baselines(org_id, suite.agent_id)
            except Exception:
                logger.warning("Baseline pre-computation failed", exc_info=True)

        for case in cases:
            try:
                state = case.captured_state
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

                fault_specs = _build_fault_specs(case.chaos_config)

                result = run_simulation(
                    context=context,
                    config=config,
                    fault_specs=fault_specs if fault_specs else None,
                )

                # Verdict evaluation — verifier registry or legacy path
                from app.feature_flags import FeatureFlags

                if FeatureFlags.use_verifier_registry():
                    from app.services.verifiers import VerifierContext, build_default_registry

                    registry = build_default_registry()
                    ctx = VerifierContext(
                        simulation_result=result,
                        case_assertions=case.assertions or [],
                        org_id=org_id,
                        agent_id=suite.agent_id,
                        contract=agent_contract,
                        baselines=precomputed_baselines,
                    )
                    verifier_outputs = registry.run_all(ctx)
                    assertion_results = []
                    for vo in verifier_outputs:
                        assertion_results.extend(vo.assertions)

                    # Persist individual verifier results
                    await self._persist_verifier_results_async(
                        run.id, case.id, verifier_outputs,
                    )
                else:
                    assertion_results = _evaluate_full(
                        result,
                        case.assertions or [],
                        org_id=org_id,
                        agent_id=suite.agent_id,
                        contract=agent_contract,
                        baselines=precomputed_baselines,
                    )

                all_passed = all(
                    a["passed"]
                    for a in assertion_results
                    if a.get("severity") in ("error", "critical")
                )
                status = TestResultStatus.PASSED if all_passed else TestResultStatus.FAILED

                await self.tests.create_result(
                    run_id=run.id,
                    case_id=case.id,
                    status=status,
                    duration_ms=result.total_duration_ms,
                    assertion_results=assertion_results,
                    replay_log=result.to_dict()["steps"],
                )

                if all_passed:
                    passed_count += 1
                else:
                    failed_count += 1
            except Exception as e:
                error_count += 1
                await self.tests.create_result(
                    run_id=run.id,
                    case_id=case.id,
                    status=TestResultStatus.ERROR,
                    duration_ms=0,
                    assertion_results=[],
                    replay_log=[],
                    error_message=str(e),
                )

        total_ms = int((time.monotonic() - start) * 1000)
        final_status = (
            TestRunStatus.PASSED if failed_count == 0 and error_count == 0 else TestRunStatus.FAILED
        )

        await self.tests.update_run(
            run,
            status=final_status,
            passed=passed_count,
            failed=failed_count,
            errors=error_count,
            duration_ms=total_ms,
            results_summary={
                "total": len(cases),
                "passed": passed_count,
                "failed": failed_count,
                "errors": error_count,
            },
        )

        return _run_response(run)

    async def get_run(self, org_id: UUID, run_id: UUID) -> dict:
        run = await self.tests.get_run(run_id, org_id)
        if not run:
            raise NotFoundError("Test run", str(run_id))
        return _run_response(run)

    async def get_run_results(self, org_id: UUID, run_id: UUID) -> list[dict]:
        run = await self.tests.get_run(run_id, org_id)
        if not run:
            raise NotFoundError("Test run", str(run_id))
        results = await self.tests.list_results(run_id)
        return [_result_response(r) for r in results]


def _build_fault_specs(chaos_config: dict) -> list[FaultSpec]:
    """Convert stored chaos_config to FaultSpec list for simulation engine.

    Handles three formats:
    1. targeted_faults: step-indexed (from traceforge v2)
    2. fault_specs: step-indexed (from simulation routes)
    3. world_model_scenarios: pick first non-baseline scenario's faults
    """
    specs: list[FaultSpec] = []

    # Priority 1: step-indexed targeted_faults
    for f in chaos_config.get("targeted_faults", []):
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

    # Priority 2: fault_specs key (simulation route format)
    for f in chaos_config.get("fault_specs", []):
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

    # Priority 3: World Model scenarios embedded in chaos_config
    for scenario in chaos_config.get("world_model_scenarios", []):
        if scenario.get("fault_specs"):
            for f in scenario["fault_specs"]:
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


def _suite_response(suite: object) -> dict:
    return {
        "id": str(suite.id),
        "agent_id": str(suite.agent_id),
        "name": suite.name,
        "description": suite.description,
        "created_at": suite.created_at.isoformat(),
    }


def _case_response(case: object, suite_id: UUID) -> dict:
    return {
        "id": str(case.id),
        "suite_id": str(suite_id),
        "name": case.name,
        "description": case.description,
        "source": case.source.value,
        "source_trace_id": case.source_trace_id,
        "assertions_count": len(case.assertions),
        "chaos_profile": case.chaos_config.get("profile", "none"),
        "created_at": case.created_at.isoformat(),
    }


def _run_response(run: object) -> dict:
    return {
        "id": str(run.id),
        "suite_id": str(run.suite_id),
        "trigger": run.trigger,
        "status": run.status.value,
        "total_cases": run.total_cases,
        "passed": run.passed,
        "failed": run.failed,
        "errors": run.errors,
        "duration_ms": run.duration_ms,
        "results_summary": run.results_summary,
        "created_at": run.created_at.isoformat(),
    }


def _result_response(result: object) -> dict:
    return {
        "id": str(result.id),
        "case_id": str(result.case_id),
        "status": result.status.value,
        "duration_ms": result.duration_ms,
        "assertion_results": result.assertion_results,
        "replay_log": result.replay_log,
        "error_message": result.error_message,
    }
