"""Test Explorer Agent.

Autonomously explores an agent's failure surface. Runs existing tests,
analyzes failures, generates follow-up tests targeting weak spots,
and iterates until the failure space is mapped.

Tools:
- get_agent_understanding: Build a profile of the agent from traces
- list_test_suites: See existing test suites
- get_suite_results: Get results from the last run of a suite
- run_simulation: Execute a single simulation with specified faults
- generate_test_scenario: Create a new test scenario targeting a weakness
- save_test_case: Persist a generated test case to a suite
- get_fault_taxonomy: Get production fault data
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from uuid import UUID

from app.services.agents.base import TracqAgent

logger = logging.getLogger("tracq.agents.test_explorer")


class TestExplorerAgent(TracqAgent):
    """Autonomously explores an agent's failure space.

    Given an agent, this agent:
    1. Builds understanding of the agent (tools, patterns, failures)
    2. Reviews existing test coverage
    3. Identifies gaps — untested tools, unexercised fault types
    4. Generates targeted test scenarios
    5. Runs them and analyzes results
    6. Generates follow-up tests to dig deeper into failures
    7. Produces an exploration report with coverage map
    """

    name = "test_explorer_agent"
    model = "claude-sonnet-4-20250514"
    max_iterations = 25
    max_cost_usd = 2.00

    system_prompt = """\
You are an autonomous test exploration agent. Your job is to systematically \
discover failure modes in an AI agent by running tests, analyzing results, \
and generating follow-up tests.

STRATEGY:
1. First, understand the agent — what tools it uses, what it does, \
   how it typically behaves.
2. Check existing test coverage — what's already tested?
3. Get the fault taxonomy — what errors actually happen in production?
4. Identify gaps: untested tools, untested fault types, untested \
   tool combinations.
5. Generate targeted test scenarios for the biggest gaps.
6. Run the scenarios. Analyze failures.
7. For each failure, generate a follow-up test that probes deeper:
   - If a tool failure wasn't handled, test with different error codes
   - If the agent hallucinated, test with less data available
   - If it was slow, test with tighter latency constraints
8. Continue until you've mapped the failure surface or hit limits.

OUTPUT FORMAT:
Return a JSON object:
{
  "exploration_summary": {
    "total_tests_run": N,
    "passed": N,
    "failed": N,
    "coverage_before": {"tools_tested": [], "fault_types_tested": []},
    "coverage_after": {"tools_tested": [], "fault_types_tested": []},
    "new_tests_generated": N,
    "new_tests_saved": N
  },
  "failure_map": [
    {
      "tool": "name",
      "fault_type": "type",
      "agent_behavior": "what the agent did",
      "severity": "critical|high|medium|low",
      "recommendation": "what to fix"
    }
  ],
  "coverage_gaps": [
    {"gap": "description", "risk": "high|medium|low"}
  ],
  "next_steps": ["what to explore next"]
}

Be systematic. Don't run the same test twice. Focus on high-risk gaps first. \
Stop early if you find a critical failure that needs immediate attention."""

    def __init__(self, org_id: UUID, agent_id: UUID) -> None:
        self._org_id = org_id
        self._agent_id = agent_id
        super().__init__()

    def _setup_tools(self) -> None:
        self.register_tool(
            name="get_agent_understanding",
            description=(
                "Build a comprehensive profile of the agent from its production traces. "
                "Returns tool profiles, sequences, failure modes, success rate, costs."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._get_agent_understanding,
        )

        self.register_tool(
            name="list_test_suites",
            description=(
                "List all test suites for this agent with case counts and last run status."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._list_test_suites,
        )

        self.register_tool(
            name="get_suite_results",
            description=(
                "Get the test cases and last run results for a suite. "
                "Shows which cases passed/failed and why."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "suite_id": {
                        "type": "string",
                        "description": "The suite UUID",
                    },
                },
                "required": ["suite_id"],
            },
            handler=self._get_suite_results,
        )

        self.register_tool(
            name="run_simulation",
            description=(
                "Execute a single simulation. Provide a user message, tool definitions, "
                "expected trajectory, and optional fault specs. Returns step-by-step results."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "user_message": {
                        "type": "string",
                        "description": "The user message to start the simulation",
                    },
                    "system_prompt": {
                        "type": "string",
                        "description": "The agent's system prompt",
                    },
                    "tool_definitions": {
                        "type": "array",
                        "description": "Anthropic-format tool definitions",
                    },
                    "expected_trajectory": {
                        "type": "array",
                        "description": "Expected tool call sequence from a real trace",
                    },
                    "fault_specs": {
                        "type": "array",
                        "description": "Faults to inject: [{tool_name, fault_type, parameters}]",
                    },
                },
                "required": ["user_message", "system_prompt", "tool_definitions"],
            },
            handler=self._run_simulation,
        )

        self.register_tool(
            name="generate_test_scenario",
            description=(
                "Generate a test scenario targeting a specific weakness. "
                "Provide the gap description and it returns a full scenario spec."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "gap_description": {
                        "type": "string",
                        "description": "What weakness or gap to target",
                    },
                    "tool_name": {
                        "type": "string",
                        "description": "Optional: specific tool to test",
                    },
                    "fault_type": {
                        "type": "string",
                        "description": "Optional: specific fault type to inject",
                    },
                    "agent_system_prompt": {
                        "type": "string",
                        "description": "The agent's system prompt for context",
                    },
                },
                "required": ["gap_description"],
            },
            handler=self._generate_test_scenario,
        )

        self.register_tool(
            name="save_test_case",
            description=(
                "Save a generated test case to the agent's default test suite. "
                "Provide name, description, captured state, and chaos config."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Test case name (snake_case)",
                    },
                    "description": {
                        "type": "string",
                        "description": "What this test verifies",
                    },
                    "captured_state": {
                        "type": "object",
                        "description": "Agent state: system_prompt, tool_definitions, input, trajectory",
                    },
                    "chaos_config": {
                        "type": "object",
                        "description": "Fault injection config",
                    },
                    "assertions": {
                        "type": "array",
                        "description": "Assertion specs",
                    },
                },
                "required": ["name", "description", "captured_state", "chaos_config"],
            },
            handler=self._save_test_case,
        )

        self.register_tool(
            name="get_fault_taxonomy",
            description=(
                "Get structured fault data from production. Per-tool fault types "
                "with frequencies. Use to identify which faults to test."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._get_fault_taxonomy,
        )

    # --- Tool handlers ---

    async def _get_agent_understanding(self) -> dict[str, Any]:
        from app.services.agent_understanding import build_agent_understanding

        understanding = build_agent_understanding(self._org_id, self._agent_id)
        return understanding.to_dict()

    async def _list_test_suites(self) -> list[dict[str, Any]]:
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestSuite

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                result = await session.execute(
                    select(TestSuite).where(
                        TestSuite.org_id == self._org_id,
                        TestSuite.agent_id == self._agent_id,
                    )
                )
                suites = list(result.scalars().all())
                return [
                    {
                        "id": str(s.id),
                        "name": s.name,
                        "description": s.description,
                        "created_at": s.created_at.isoformat(),
                    }
                    for s in suites
                ]
        finally:
            await engine.dispose()

    async def _get_suite_results(self, suite_id: str) -> dict[str, Any]:
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestCase, TestResult, TestRun

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                # Get cases
                cases_result = await session.execute(
                    select(TestCase).where(TestCase.suite_id == UUID(suite_id))
                )
                cases = list(cases_result.scalars().all())

                # Get latest run
                run_result = await session.execute(
                    select(TestRun)
                    .where(TestRun.suite_id == UUID(suite_id))
                    .order_by(TestRun.created_at.desc())
                    .limit(1)
                )
                run = run_result.scalar_one_or_none()

                results = []
                if run:
                    res_result = await session.execute(
                        select(TestResult).where(TestResult.run_id == run.id)
                    )
                    results = list(res_result.scalars().all())

                result_map = {str(r.case_id): r for r in results}

                return {
                    "suite_id": suite_id,
                    "last_run": {
                        "id": str(run.id),
                        "status": run.status.value,
                        "passed": run.passed,
                        "failed": run.failed,
                        "errors": run.errors,
                    }
                    if run
                    else None,
                    "cases": [
                        {
                            "id": str(c.id),
                            "name": c.name,
                            "description": c.description,
                            "source": c.source.value,
                            "last_result": (
                                {
                                    "status": result_map[str(c.id)].status.value,
                                    "assertion_results": result_map[str(c.id)].assertion_results,
                                    "error_message": result_map[str(c.id)].error_message,
                                }
                                if str(c.id) in result_map
                                else None
                            ),
                            "chaos_config_summary": {
                                "profile": c.chaos_config.get("profile", "none"),
                                "fault_count": len(
                                    c.chaos_config.get("targeted_faults", [])
                                    + c.chaos_config.get("fault_specs", [])
                                ),
                            },
                        }
                        for c in cases
                    ],
                }
        finally:
            await engine.dispose()

    async def _run_simulation(
        self,
        user_message: str,
        system_prompt: str,
        tool_definitions: list[dict[str, Any]],
        expected_trajectory: list[dict[str, Any]] | None = None,
        fault_specs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        from app.services.simulation.engine import run_simulation
        from app.services.simulation.types import (
            AgentContext,
            FaultSpec,
            FaultType,
            SimulationConfig,
        )

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        config = SimulationConfig(
            provider="anthropic",
            model="claude-sonnet-4-20250514",
            api_key=api_key,
            temperature=0.0,
        )

        context = AgentContext(
            system_prompt=system_prompt,
            tool_definitions=tool_definitions,
            initial_user_message=user_message,
            expected_trajectory=expected_trajectory or [],
            expected_final_output="",
        )

        specs = []
        if fault_specs:
            for fs in fault_specs:
                try:
                    specs.append(
                        FaultSpec(
                            step=fs.get("step", 0),
                            fault_type=FaultType(fs["fault_type"]),
                            parameters=fs.get("parameters", {}),
                            tool_name=fs.get("tool_name"),
                        )
                    )
                except (KeyError, ValueError):
                    continue

        result = run_simulation(
            context=context,
            config=config,
            fault_specs=specs if specs else None,
        )

        return result.to_dict()

    async def _generate_test_scenario(
        self,
        gap_description: str,
        tool_name: str | None = None,
        fault_type: str | None = None,
        agent_system_prompt: str | None = None,
    ) -> dict[str, Any]:
        import anthropic

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        client = anthropic.AsyncAnthropic(api_key=api_key)

        prompt = (
            f"Generate a test scenario for this gap:\n{gap_description}\n\n"
        )
        if tool_name:
            prompt += f"Target tool: {tool_name}\n"
        if fault_type:
            prompt += f"Fault type to inject: {fault_type}\n"
        if agent_system_prompt:
            prompt += f"Agent system prompt: {agent_system_prompt[:500]}\n"

        prompt += (
            "\nReturn JSON:\n"
            '{"name": "snake_case_name", '
            '"description": "what this tests", '
            '"user_message": "the test input", '
            '"fault_specs": [{"tool_name": "...", "fault_type": "...", "parameters": {}}], '
            '"assertions": [{"name": "...", "type": "...", "expected": "..."}]}'
        )

        response = await client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            temperature=0.3,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"error": "Failed to parse scenario", "raw": raw[:500]}

    async def _save_test_case(
        self,
        name: str,
        description: str,
        captured_state: dict[str, Any],
        chaos_config: dict[str, Any],
        assertions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        from sqlalchemy import select
        from sqlalchemy.dialects.postgresql import insert
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestCase, TestCaseSource, TestSuite

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                # Ensure default suite exists
                await session.execute(
                    insert(TestSuite)
                    .values(
                        org_id=self._org_id,
                        agent_id=self._agent_id,
                        name="default",
                        description="Auto-generated regression suite",
                    )
                    .on_conflict_do_nothing(constraint="uq_test_suite_org_agent_name")
                )
                await session.flush()

                suite = (
                    await session.execute(
                        select(TestSuite).where(
                            TestSuite.org_id == self._org_id,
                            TestSuite.agent_id == self._agent_id,
                            TestSuite.name == "default",
                        )
                    )
                ).scalar_one()

                case = TestCase(
                    suite_id=suite.id,
                    name=name,
                    description=description,
                    source=TestCaseSource.AUTO_FAILURE,
                    captured_state=captured_state,
                    assertions=assertions or [],
                    chaos_config=chaos_config,
                )
                session.add(case)
                await session.commit()

                return {
                    "saved": True,
                    "case_id": str(case.id),
                    "suite_id": str(suite.id),
                    "name": name,
                }
        except Exception as e:
            return {"saved": False, "error": str(e)}
        finally:
            await engine.dispose()

    async def _get_fault_taxonomy(self) -> dict[str, list[dict[str, Any]]]:
        from app.services.fault_taxonomy import get_fault_taxonomy

        return get_fault_taxonomy(self._org_id, self._agent_id)
