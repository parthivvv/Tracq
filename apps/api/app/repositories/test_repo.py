from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.test_suite import (
    TestCase,
    TestCaseSource,
    TestResult,
    TestResultStatus,
    TestRun,
    TestRunStatus,
    TestSuite,
)


class TestRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # -- Suites --

    async def create_suite(
        self,
        org_id: UUID,
        agent_id: UUID,
        name: str,
        description: str = "",
    ) -> TestSuite:
        suite = TestSuite(
            org_id=org_id,
            agent_id=agent_id,
            name=name,
            description=description,
        )
        self.db.add(suite)
        await self.db.flush()
        return suite

    async def get_suite(self, suite_id: UUID, org_id: UUID) -> TestSuite | None:
        result = await self.db.execute(
            select(TestSuite).where(
                TestSuite.id == suite_id,
                TestSuite.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_or_create_default_suite(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> TestSuite:
        result = await self.db.execute(
            select(TestSuite).where(
                TestSuite.org_id == org_id,
                TestSuite.agent_id == agent_id,
                TestSuite.name == "default",
            )
        )
        suite = result.scalar_one_or_none()
        if suite:
            return suite
        return await self.create_suite(org_id, agent_id, "default", "Auto-generated suite")

    async def list_suites(self, org_id: UUID) -> list[TestSuite]:
        result = await self.db.execute(
            select(TestSuite)
            .where(TestSuite.org_id == org_id)
            .order_by(TestSuite.created_at.desc())
        )
        return list(result.scalars().all())

    # -- Cases --

    async def create_case(
        self,
        suite_id: UUID,
        name: str,
        description: str,
        source: TestCaseSource,
        source_trace_id: str,
        captured_state: dict,
        assertions: list[dict],
        chaos_config: dict,
    ) -> TestCase:
        case = TestCase(
            suite_id=suite_id,
            name=name,
            description=description,
            source=source,
            source_trace_id=source_trace_id,
            captured_state=captured_state,
            assertions=assertions,
            chaos_config=chaos_config,
        )
        self.db.add(case)
        await self.db.flush()
        return case

    async def list_cases(self, suite_id: UUID) -> list[TestCase]:
        result = await self.db.execute(
            select(TestCase)
            .where(TestCase.suite_id == suite_id)
            .order_by(TestCase.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_case(self, case_id: UUID) -> TestCase | None:
        result = await self.db.execute(select(TestCase).where(TestCase.id == case_id))
        return result.scalar_one_or_none()

    # -- Runs --

    async def create_run(
        self,
        suite_id: UUID,
        org_id: UUID,
        trigger: str = "manual",
    ) -> TestRun:
        cases = await self.list_cases(suite_id)
        run = TestRun(
            suite_id=suite_id,
            org_id=org_id,
            trigger=trigger,
            total_cases=len(cases),
        )
        self.db.add(run)
        await self.db.flush()
        return run

    async def update_run(
        self,
        run: TestRun,
        status: TestRunStatus,
        passed: int = 0,
        failed: int = 0,
        errors: int = 0,
        duration_ms: int = 0,
        results_summary: dict | None = None,
    ) -> TestRun:
        run.status = status
        run.passed = passed
        run.failed = failed
        run.errors = errors
        run.duration_ms = duration_ms
        if results_summary:
            run.results_summary = results_summary
        await self.db.flush()
        return run

    async def get_run(self, run_id: UUID, org_id: UUID) -> TestRun | None:
        result = await self.db.execute(
            select(TestRun).where(
                TestRun.id == run_id,
                TestRun.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_runs(self, suite_id: UUID) -> list[TestRun]:
        result = await self.db.execute(
            select(TestRun).where(TestRun.suite_id == suite_id).order_by(TestRun.created_at.desc())
        )
        return list(result.scalars().all())

    # -- Results --

    async def create_result(
        self,
        run_id: UUID,
        case_id: UUID,
        status: TestResultStatus,
        duration_ms: int,
        assertion_results: list[dict],
        replay_log: list[dict],
        error_message: str = "",
    ) -> TestResult:
        result = TestResult(
            run_id=run_id,
            case_id=case_id,
            status=status,
            duration_ms=duration_ms,
            assertion_results=assertion_results,
            replay_log=replay_log,
            error_message=error_message,
        )
        self.db.add(result)
        await self.db.flush()
        return result

    async def list_results(self, run_id: UUID) -> list[TestResult]:
        result = await self.db.execute(
            select(TestResult).where(TestResult.run_id == run_id).order_by(TestResult.created_at)
        )
        return list(result.scalars().all())
