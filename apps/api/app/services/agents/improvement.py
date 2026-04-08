"""Continuous Improvement Agent.

Monitors agent health over time, detects anomalies, identifies regressions,
generates new tests for emerging failure patterns, retires obsolete tests,
and produces actionable improvement reports.

Tools:
- get_health_snapshot: Current agent health metrics
- get_trend_data: Time-series metrics for trend analysis
- detect_anomalies: Find statistical anomalies in recent data
- get_test_suite_health: Test pass rates and flaky tests
- get_recent_failures: New failure patterns not yet covered by tests
- generate_test_for_pattern: Create a test targeting an emerging pattern
- retire_test_case: Mark a test as obsolete
- get_deployment_history: Recent agent version changes
- run_root_cause_analysis: Delegate to RootCauseAgent for deep analysis
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.services.agents.base import TracqAgent

logger = logging.getLogger("tracq.agents.improvement")


class ImprovementAgent(TracqAgent):
    """Monitors agent health and drives continuous quality improvement.

    This agent runs periodically (hourly/daily) and:
    1. Takes a health snapshot — error rates, latencies, costs
    2. Compares against baselines — detects regressions and anomalies
    3. Checks test coverage — finds gaps from new failure patterns
    4. Generates tests for uncovered failures
    5. Retires tests that are no longer relevant
    6. Produces an improvement report with prioritized actions
    """

    name = "improvement_agent"
    model = "claude-sonnet-4-20250514"
    max_iterations = 20
    max_cost_usd = 1.50

    system_prompt = """\
You are a continuous improvement agent for AI agent quality. You monitor \
production health, detect regressions, and maintain the test suite.

YOUR RESPONSIBILITIES:
1. Health monitoring — are error rates, latencies, costs within normal bounds?
2. Anomaly detection — has anything changed significantly in the last 24h?
3. Regression detection — did a recent deployment break something?
4. Test coverage maintenance — are new failure patterns covered by tests?
5. Test hygiene — are there stale, flaky, or redundant tests?

APPROACH:
1. Start with a health snapshot to understand current state.
2. Get trend data to see if things are getting better or worse.
3. Run anomaly detection to find sudden changes.
4. If anomalies exist, check deployment history for correlation.
5. Get recent failures and check if they're covered by existing tests.
6. For uncovered failures, generate targeted tests.
7. Check test suite health — retire flaky or always-passing tests.
8. Produce an improvement report.

OUTPUT FORMAT:
Return a JSON object:
{
  "health_status": {
    "overall": "healthy|degraded|critical",
    "error_rate": {"current": 0.05, "baseline": 0.02, "trend": "rising"},
    "p95_latency_ms": {"current": 1200, "baseline": 800, "trend": "stable"},
    "cost_per_trace": {"current": 0.03, "baseline": 0.025, "trend": "stable"}
  },
  "anomalies": [
    {
      "metric": "what changed",
      "severity": "critical|warning|info",
      "description": "details",
      "likely_cause": "analysis",
      "correlated_deployment": "version if applicable"
    }
  ],
  "test_suite_actions": {
    "tests_generated": [
      {"name": "test_name", "reason": "why it was created", "target": "what it tests"}
    ],
    "tests_retired": [
      {"name": "test_name", "reason": "why it was retired"}
    ],
    "flaky_tests": [
      {"name": "test_name", "flake_rate": 0.3, "recommendation": "fix or delete"}
    ]
  },
  "recommendations": [
    {
      "action": "what to do",
      "priority": "critical|high|medium|low",
      "category": "reliability|performance|cost|security",
      "effort": "small|medium|large"
    }
  ],
  "next_review": "when to run this agent again"
}

Be data-driven. Don't raise false alarms. Only flag anomalies that are \
statistically significant. Prioritize actions by impact."""

    def __init__(self, org_id: UUID, agent_id: UUID) -> None:
        self._org_id = org_id
        self._agent_id = agent_id
        super().__init__()

    def _setup_tools(self) -> None:
        self.register_tool(
            name="get_health_snapshot",
            description=(
                "Get current agent health metrics: error rate, p50/p95/p99 latency, "
                "avg cost, trace count, tool error rates. Covers last 24h vs last 7d baseline."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._get_health_snapshot,
        )

        self.register_tool(
            name="get_trend_data",
            description=(
                "Get time-series metrics bucketed by hour for the last N hours. "
                "Shows error rate, latency, cost, and volume trends."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hours_back": {
                        "type": "integer",
                        "description": "How many hours of history",
                        "default": 72,
                    },
                    "bucket_hours": {
                        "type": "integer",
                        "description": "Bucket size in hours",
                        "default": 1,
                    },
                },
            },
            handler=self._get_trend_data,
        )

        self.register_tool(
            name="detect_anomalies",
            description=(
                "Statistical anomaly detection. Compares last 24h metrics against "
                "7-day baselines using z-scores. Returns anomalies with severity."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._detect_anomalies,
        )

        self.register_tool(
            name="get_test_suite_health",
            description=(
                "Analyze test suite quality: pass rates per case, flaky tests "
                "(pass sometimes, fail sometimes), always-passing tests, test freshness."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._get_test_suite_health,
        )

        self.register_tool(
            name="get_recent_failures",
            description=(
                "Get failure patterns from the last 24h that are NOT covered by "
                "existing test cases. These are candidates for new tests."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hours_back": {
                        "type": "integer",
                        "description": "How many hours back to check",
                        "default": 24,
                    },
                },
            },
            handler=self._get_recent_failures,
        )

        self.register_tool(
            name="generate_test_for_pattern",
            description=(
                "Generate and save a test case targeting a specific failure pattern. "
                "Provide the tool name, fault type, and description."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tool_name": {
                        "type": "string",
                        "description": "The tool that's failing",
                    },
                    "fault_type": {
                        "type": "string",
                        "description": "Type of fault: timeout, rate_limit, server_error, etc.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Human description of what to test",
                    },
                    "status_code": {
                        "type": "integer",
                        "description": "HTTP status code to simulate",
                        "default": 500,
                    },
                },
                "required": ["tool_name", "fault_type", "description"],
            },
            handler=self._generate_test_for_pattern,
        )

        self.register_tool(
            name="retire_test_case",
            description=(
                "Mark a test case as retired/deleted. Use for tests that are "
                "always passing (no longer catching regressions), flaky, or testing "
                "behavior that no longer exists."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "case_id": {
                        "type": "string",
                        "description": "The test case UUID to retire",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Why this test is being retired",
                    },
                },
                "required": ["case_id", "reason"],
            },
            handler=self._retire_test_case,
        )

        self.register_tool(
            name="get_deployment_history",
            description=(
                "Get recent agent version changes. Shows when new versions were "
                "deployed and whether metrics changed after deployment."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "days_back": {
                        "type": "integer",
                        "description": "How many days of history",
                        "default": 7,
                    },
                },
            },
            handler=self._get_deployment_history,
        )

    # --- Tool handlers ---

    async def _get_health_snapshot(self) -> dict[str, Any]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
        }

        # Current (last 24h)
        current = client.query(
            """
            SELECT
                count() as traces,
                countIf(status != 'ok') / count() as error_rate,
                avg(duration_ms) as avg_duration,
                quantile(0.50)(duration_ms) as p50_duration,
                quantile(0.95)(duration_ms) as p95_duration,
                quantile(0.99)(duration_ms) as p99_duration,
                avg(total_cost_usd) as avg_cost,
                sum(total_cost_usd) as total_cost
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 24 HOUR
            """,
            parameters=params,
        )

        # Baseline (last 7d, excluding last 24h)
        baseline = client.query(
            """
            SELECT
                count() as traces,
                countIf(status != 'ok') / count() as error_rate,
                avg(duration_ms) as avg_duration,
                quantile(0.95)(duration_ms) as p95_duration,
                avg(total_cost_usd) as avg_cost
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 7 DAY
              AND started_at <= now() - INTERVAL 24 HOUR
            """,
            parameters=params,
        )

        # Per-tool error rates (current)
        tool_health = client.query(
            """
            SELECT
                tool_name,
                count() as calls,
                countIf(status_code >= 400) / count() as error_rate,
                avg(latency_ms) as avg_latency,
                quantile(0.95)(latency_ms) as p95_latency
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 24 HOUR
            GROUP BY tool_name
            ORDER BY calls DESC
            """,
            parameters=params,
        )

        def _row_or_zero(result, idx, default=0):
            if result.result_rows and result.result_rows[0][0] > 0:
                return result.result_rows[0][idx]
            return default

        return {
            "current_24h": {
                "traces": int(_row_or_zero(current, 0)),
                "error_rate": round(float(_row_or_zero(current, 1)), 4),
                "avg_duration_ms": round(float(_row_or_zero(current, 2))),
                "p50_duration_ms": round(float(_row_or_zero(current, 3))),
                "p95_duration_ms": round(float(_row_or_zero(current, 4))),
                "p99_duration_ms": round(float(_row_or_zero(current, 5))),
                "avg_cost_usd": round(float(_row_or_zero(current, 6)), 4),
                "total_cost_usd": round(float(_row_or_zero(current, 7)), 4),
            },
            "baseline_7d": {
                "traces": int(_row_or_zero(baseline, 0)),
                "error_rate": round(float(_row_or_zero(baseline, 1)), 4),
                "avg_duration_ms": round(float(_row_or_zero(baseline, 2))),
                "p95_duration_ms": round(float(_row_or_zero(baseline, 3))),
                "avg_cost_usd": round(float(_row_or_zero(baseline, 4)), 4),
            },
            "tool_health": [
                {
                    "tool_name": str(r[0]),
                    "calls": int(r[1]),
                    "error_rate": round(float(r[2]), 4),
                    "avg_latency_ms": round(float(r[3])),
                    "p95_latency_ms": round(float(r[4])),
                }
                for r in tool_health.result_rows
            ],
        }

    async def _get_trend_data(
        self,
        hours_back: int = 72,
        bucket_hours: int = 1,
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "hours": hours_back,
            "bucket": bucket_hours,
        }

        result = client.query(
            """
            SELECT
                toStartOfInterval(started_at, INTERVAL {bucket:UInt32} HOUR) as ts,
                count() as traces,
                countIf(status != 'ok') / count() as error_rate,
                avg(duration_ms) as avg_duration,
                quantile(0.95)(duration_ms) as p95_duration,
                avg(total_cost_usd) as avg_cost
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL {hours:UInt32} HOUR
            GROUP BY ts
            ORDER BY ts
            """,
            parameters=params,
        )

        return [
            {
                "timestamp": str(r[0]),
                "traces": int(r[1]),
                "error_rate": round(float(r[2]), 4),
                "avg_duration_ms": round(float(r[3])),
                "p95_duration_ms": round(float(r[4])),
                "avg_cost_usd": round(float(r[5]), 4),
            }
            for r in result.result_rows
        ]

    async def _detect_anomalies(self) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
        }

        # Get hourly metrics for last 7 days
        result = client.query(
            """
            SELECT
                toStartOfHour(started_at) as hour,
                count() as traces,
                countIf(status != 'ok') as errors,
                avg(duration_ms) as avg_duration,
                avg(total_cost_usd) as avg_cost
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 7 DAY
            GROUP BY hour
            ORDER BY hour
            """,
            parameters=params,
        )

        if len(result.result_rows) < 24:
            return [{"info": "Insufficient data for anomaly detection (need 24+ hours)"}]

        # Calculate baselines from first 6 days
        rows = result.result_rows
        baseline_rows = rows[:-24] if len(rows) > 24 else rows[:len(rows) // 2]
        recent_rows = rows[-24:]

        if not baseline_rows:
            return [{"info": "Insufficient baseline data"}]

        anomalies = []

        # Check each metric
        for metric_idx, metric_name in [(1, "trace_volume"), (2, "error_count"), (3, "avg_duration_ms"), (4, "avg_cost")]:
            baseline_vals = [float(r[metric_idx]) for r in baseline_rows]
            recent_vals = [float(r[metric_idx]) for r in recent_rows]

            if not baseline_vals:
                continue

            baseline_mean = sum(baseline_vals) / len(baseline_vals)
            baseline_std = (
                sum((v - baseline_mean) ** 2 for v in baseline_vals) / len(baseline_vals)
            ) ** 0.5

            if baseline_std == 0:
                continue

            recent_mean = sum(recent_vals) / len(recent_vals)
            z_score = (recent_mean - baseline_mean) / baseline_std

            if abs(z_score) > 2.5:
                direction = "increased" if z_score > 0 else "decreased"
                severity = "critical" if abs(z_score) > 4 else "warning"

                anomalies.append({
                    "metric": metric_name,
                    "severity": severity,
                    "z_score": round(z_score, 2),
                    "baseline_mean": round(baseline_mean, 4),
                    "recent_mean": round(recent_mean, 4),
                    "change_pct": round(
                        ((recent_mean - baseline_mean) / baseline_mean * 100)
                        if baseline_mean > 0
                        else 0,
                        1,
                    ),
                    "description": (
                        f"{metric_name} has {direction} significantly: "
                        f"{round(baseline_mean, 2)} → {round(recent_mean, 2)} "
                        f"(z={round(z_score, 2)})"
                    ),
                })

        # Per-tool anomalies
        tool_result = client.query(
            """
            SELECT
                tool_name,
                countIf(started_at > now() - INTERVAL 24 HOUR AND status_code >= 400)
                    / greatest(countIf(started_at > now() - INTERVAL 24 HOUR), 1) as recent_err,
                countIf(started_at <= now() - INTERVAL 24 HOUR AND status_code >= 400)
                    / greatest(countIf(started_at <= now() - INTERVAL 24 HOUR), 1) as baseline_err,
                countIf(started_at > now() - INTERVAL 24 HOUR) as recent_count
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 7 DAY
            GROUP BY tool_name
            HAVING recent_count >= 10
            """,
            parameters=params,
        )

        for r in tool_result.result_rows:
            tool_name = str(r[0])
            recent_err = float(r[1])
            baseline_err = float(r[2])

            if recent_err > baseline_err + 0.1 and recent_err > 0.05:
                anomalies.append({
                    "metric": f"tool_error_rate:{tool_name}",
                    "severity": "warning" if recent_err < 0.3 else "critical",
                    "baseline_error_rate": round(baseline_err, 4),
                    "recent_error_rate": round(recent_err, 4),
                    "description": (
                        f"Tool '{tool_name}' error rate spiked: "
                        f"{round(baseline_err * 100, 1)}% → {round(recent_err * 100, 1)}%"
                    ),
                })

        return anomalies if anomalies else [{"info": "No anomalies detected"}]

    async def _get_test_suite_health(self) -> dict[str, Any]:
        from sqlalchemy import func, select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestCase, TestResult, TestRun, TestSuite

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                # Get suites
                suites_result = await session.execute(
                    select(TestSuite).where(
                        TestSuite.org_id == self._org_id,
                        TestSuite.agent_id == self._agent_id,
                    )
                )
                suites = list(suites_result.scalars().all())

                if not suites:
                    return {"suites": [], "total_cases": 0, "flaky_tests": []}

                suite_health = []
                all_flaky = []

                for suite in suites:
                    # Get cases
                    cases_result = await session.execute(
                        select(TestCase).where(TestCase.suite_id == suite.id)
                    )
                    cases = list(cases_result.scalars().all())

                    # Get last 5 runs
                    runs_result = await session.execute(
                        select(TestRun)
                        .where(TestRun.suite_id == suite.id)
                        .order_by(TestRun.created_at.desc())
                        .limit(5)
                    )
                    runs = list(runs_result.scalars().all())

                    # Per-case pass rate across runs
                    case_stats = []
                    for case in cases:
                        if not runs:
                            case_stats.append({
                                "case_id": str(case.id),
                                "name": case.name,
                                "runs": 0,
                                "pass_rate": None,
                            })
                            continue

                        results_result = await session.execute(
                            select(TestResult).where(
                                TestResult.case_id == case.id,
                                TestResult.run_id.in_([r.id for r in runs]),
                            )
                        )
                        results = list(results_result.scalars().all())

                        if not results:
                            case_stats.append({
                                "case_id": str(case.id),
                                "name": case.name,
                                "runs": 0,
                                "pass_rate": None,
                            })
                            continue

                        passed = sum(1 for r in results if r.status.value == "passed")
                        pass_rate = passed / len(results)

                        case_stats.append({
                            "case_id": str(case.id),
                            "name": case.name,
                            "runs": len(results),
                            "pass_rate": round(pass_rate, 2),
                        })

                        # Flaky: passes sometimes, fails sometimes (not always one)
                        if 0 < pass_rate < 1 and len(results) >= 3:
                            all_flaky.append({
                                "case_id": str(case.id),
                                "name": case.name,
                                "suite": suite.name,
                                "pass_rate": round(pass_rate, 2),
                                "total_runs": len(results),
                            })

                    suite_health.append({
                        "suite_id": str(suite.id),
                        "name": suite.name,
                        "total_cases": len(cases),
                        "total_runs": len(runs),
                        "case_stats": case_stats,
                    })

                return {
                    "suites": suite_health,
                    "total_cases": sum(len(s.get("case_stats", [])) for s in suite_health),
                    "flaky_tests": all_flaky,
                }
        finally:
            await engine.dispose()

    async def _get_recent_failures(
        self,
        hours_back: int = 24,
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "hours": hours_back,
        }

        # Get recent error patterns
        result = client.query(
            """
            SELECT
                tool_name, status_code, error,
                count() as cnt,
                min(started_at) as first_seen,
                max(started_at) as last_seen
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND (status_code >= 400 OR error != '')
              AND started_at > now() - INTERVAL {hours:UInt32} HOUR
            GROUP BY tool_name, status_code, error
            ORDER BY cnt DESC
            LIMIT 30
            """,
            parameters=params,
        )

        failures = [
            {
                "tool_name": str(r[0]),
                "status_code": int(r[1]),
                "error": str(r[2])[:200],
                "count": int(r[3]),
                "first_seen": str(r[4]),
                "last_seen": str(r[5]),
            }
            for r in result.result_rows
        ]

        # Check which patterns are covered by existing test cases
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestCase, TestSuite

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                cases_result = await session.execute(
                    select(TestCase)
                    .join(TestSuite)
                    .where(
                        TestSuite.org_id == self._org_id,
                        TestSuite.agent_id == self._agent_id,
                    )
                )
                cases = list(cases_result.scalars().all())
        finally:
            await engine.dispose()

        # Build set of covered tool+fault patterns
        covered = set()
        for case in cases:
            for fault in case.chaos_config.get("targeted_faults", []):
                tool = fault.get("tool_name", "")
                ftype = fault.get("fault_type", "")
                if tool and ftype:
                    covered.add(f"{tool}:{ftype}")
            for fault in case.chaos_config.get("fault_specs", []):
                tool = fault.get("tool_name", "")
                ftype = fault.get("fault_type", "")
                if tool and ftype:
                    covered.add(f"{tool}:{ftype}")

        # Mark coverage
        from app.services.fault_taxonomy import _status_to_fault_type

        for f in failures:
            fault_type = _status_to_fault_type(f["status_code"], f["error"])
            f["fault_type"] = fault_type
            f["covered_by_test"] = f"{f['tool_name']}:{fault_type}" in covered

        uncovered = [f for f in failures if not f.get("covered_by_test")]
        return {
            "total_failure_patterns": len(failures),
            "uncovered_patterns": len(uncovered),
            "failures": failures,
            "uncovered": uncovered,
        }

    async def _generate_test_for_pattern(
        self,
        tool_name: str,
        fault_type: str,
        description: str,
        status_code: int = 500,
    ) -> dict[str, Any]:
        from app.services.agent_understanding import build_agent_understanding

        understanding = build_agent_understanding(self._org_id, self._agent_id)

        # Build a test case from the agent understanding + fault pattern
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

                # Find a representative trajectory for this tool
                trajectory = []
                for seq in understanding.typical_tool_sequences:
                    if tool_name in seq:
                        trajectory = [
                            {"tool_name": t, "expected_output": {}, "expected_status_code": 200}
                            for t in seq
                        ]
                        break

                case_name = f"auto_{tool_name}_{fault_type}_{status_code}"
                case = TestCase(
                    suite_id=suite.id,
                    name=case_name,
                    description=description,
                    source=TestCaseSource.AUTO_FAILURE,
                    captured_state={
                        "system_prompt": understanding.system_prompt,
                        "tool_definitions": understanding.tool_definitions,
                        "full_input": f"Test: {description}",
                        "tool_call_sequence": trajectory,
                    },
                    assertions=[
                        {"name": "completes", "type": "completion", "severity": "error"},
                        {"name": "handles_fault", "type": "fault_handling", "severity": "error"},
                    ],
                    chaos_config={
                        "profile": f"auto_{fault_type}",
                        "targeted_faults": [
                            {
                                "tool_name": tool_name,
                                "fault_type": fault_type,
                                "parameters": {"status_code": status_code},
                            },
                        ],
                    },
                )
                session.add(case)
                await session.commit()

                return {
                    "saved": True,
                    "case_id": str(case.id),
                    "name": case_name,
                    "suite_id": str(suite.id),
                }
        except Exception as e:
            return {"saved": False, "error": str(e)}
        finally:
            await engine.dispose()

    async def _retire_test_case(
        self,
        case_id: str,
        reason: str,
    ) -> dict[str, Any]:
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.config import get_settings
        from app.models.test_suite import TestCase

        settings = get_settings()
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        try:
            async with async_session() as session:
                case = (
                    await session.execute(
                        select(TestCase).where(TestCase.id == UUID(case_id))
                    )
                ).scalar_one_or_none()

                if not case:
                    return {"retired": False, "error": f"Case {case_id} not found"}

                # Soft delete: update chaos_config to mark as retired
                case.chaos_config = {
                    **case.chaos_config,
                    "_retired": True,
                    "_retired_reason": reason,
                }
                await session.commit()

                return {
                    "retired": True,
                    "case_id": case_id,
                    "name": case.name,
                    "reason": reason,
                }
        except Exception as e:
            return {"retired": False, "error": str(e)}
        finally:
            await engine.dispose()

    async def _get_deployment_history(
        self,
        days_back: int = 7,
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "days": days_back,
        }

        result = client.query(
            """
            SELECT
                agent_version,
                min(started_at) as first_seen,
                max(started_at) as last_seen,
                count() as trace_count,
                countIf(status != 'ok') / count() as error_rate,
                avg(duration_ms) as avg_duration,
                avg(total_cost_usd) as avg_cost
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND agent_version != ''
              AND started_at > now() - INTERVAL {days:UInt32} DAY
            GROUP BY agent_version
            ORDER BY first_seen DESC
            """,
            parameters=params,
        )

        return [
            {
                "version": str(r[0]),
                "first_seen": str(r[1]),
                "last_seen": str(r[2]),
                "trace_count": int(r[3]),
                "error_rate": round(float(r[4]), 4),
                "avg_duration_ms": round(float(r[5])),
                "avg_cost_usd": round(float(r[6]), 4),
            }
            for r in result.result_rows
        ]
