"""Materializer — converts proactive scenario draft_case into a real TestCase.

Uses the existing test system. Does not build a second runner.
Tags cases as PROACTIVE source and uses a per-agent "Proactive Scenarios"
suite rather than creating endless suites.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proactive_scenario import ProactiveScenario, ScenarioStatus
from app.models.test_suite import TestCase, TestCaseSource, TestSuite
from app.repositories.proactive_scenario_repo import ProactiveScenarioRepository


_PROACTIVE_SUITE_NAME = "proactive-scenarios"


async def get_or_create_proactive_suite(
    db: AsyncSession,
    org_id: UUID,
    agent_id: UUID,
) -> TestSuite:
    """Get or create the per-agent proactive scenarios suite."""
    from sqlalchemy import select

    result = await db.execute(
        select(TestSuite).where(
            TestSuite.org_id == org_id,
            TestSuite.agent_id == agent_id,
            TestSuite.name == _PROACTIVE_SUITE_NAME,
        )
    )
    suite = result.scalar_one_or_none()

    if suite:
        return suite

    suite = TestSuite(
        org_id=org_id,
        agent_id=agent_id,
        name=_PROACTIVE_SUITE_NAME,
        description="Auto-generated suite for proactive scenarios",
    )
    db.add(suite)
    await db.flush()
    return suite


async def materialize_scenario(
    db: AsyncSession,
    scenario: ProactiveScenario,
) -> TestCase:
    """Convert a proactive scenario's draft_case into a real TestCase.

    The draft_case must have materializable=True (or not set materializable=False).
    It should contain captured_state, assertions, and chaos_config.

    Raises ValueError if the scenario is not materializable.
    Uses the scenario ID as source_trace_id to avoid unique constraint
    collisions between proactive cases in the same suite.
    """
    draft = scenario.draft_case or {}

    # Reject non-materializable scenarios
    if draft.get("materializable") is False:
        reason = draft.get("reason", "Scenario is not materializable.")
        raise ValueError(f"Cannot materialize scenario: {reason}")

    # Validate minimum shape
    captured_state = draft.get("captured_state", {})
    if not captured_state:
        raise ValueError(
            "Cannot materialize scenario: draft_case has no captured_state. "
            "This scenario type requires manual enrichment before materialization."
        )

    suite = await get_or_create_proactive_suite(
        db, scenario.org_id, scenario.agent_id,
    )

    assertions = draft.get("assertions", [])
    chaos_config = draft.get("chaos_config", {})

    # Use scenario ID as source_trace_id to guarantee uniqueness
    # within the proactive suite (avoids uq_test_case_suite_trace collisions)
    case = TestCase(
        suite_id=suite.id,
        source=TestCaseSource.PROACTIVE,
        source_trace_id=f"proactive:{scenario.id}",
        name=scenario.title[:255],
        description=scenario.description[:500],
        captured_state=captured_state,
        assertions=assertions,
        chaos_config=chaos_config,
    )
    db.add(case)
    await db.flush()

    # Update scenario with materialization link
    repo = ProactiveScenarioRepository(db)
    await repo.set_materialized(scenario, case.id)

    return case
