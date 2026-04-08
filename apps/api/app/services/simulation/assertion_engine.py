"""Statistical assertion engine for simulation results.

Evaluates whether an agent's behavior under simulation meets
quality standards — using real statistics from production data,
not hardcoded multipliers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse
from app.services.simulation.types import SimulationResult


@dataclass
class DistributionStats:
    count: int = 0
    mean: float = 0.0
    stddev: float = 0.0
    p50: float = 0.0
    p95: float = 0.0
    p99: float = 0.0


@dataclass
class AgentBaselines:
    trace_count: int = 0
    success_rate: float = 0.0
    success_rate_ci_low: float = 0.0
    success_rate_ci_high: float = 0.0
    cost: DistributionStats = field(default_factory=DistributionStats)
    duration: DistributionStats = field(default_factory=DistributionStats)
    tool_calls_per_trace: DistributionStats = field(default_factory=DistributionStats)
    per_tool_latency: dict[str, DistributionStats] = field(default_factory=dict)


@dataclass
class AssertionResult:
    name: str
    passed: bool
    description: str
    expected: str = ""
    actual: str = ""
    severity: str = "error"


def compute_baselines(org_id: UUID, agent_id: UUID) -> AgentBaselines:
    """Query ClickHouse for population statistics on this agent."""
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "agent_id": str(agent_id)}

    result = client.query(
        """
        SELECT
            count() as cnt,
            countIf(status = 'ok') / count() as success_rate,
            avg(total_cost_usd) as avg_cost,
            stddevPop(total_cost_usd) as stddev_cost,
            quantile(0.50)(total_cost_usd) as p50_cost,
            quantile(0.95)(total_cost_usd) as p95_cost,
            quantile(0.99)(total_cost_usd) as p99_cost,
            avg(duration_ms) as avg_duration,
            stddevPop(duration_ms) as stddev_duration,
            quantile(0.50)(duration_ms) as p50_duration,
            quantile(0.95)(duration_ms) as p95_duration,
            quantile(0.99)(duration_ms) as p99_duration,
            avg(tool_call_count) as avg_tools,
            stddevPop(tool_call_count) as stddev_tools,
            quantile(0.95)(tool_call_count) as p95_tools
        FROM traces
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        """,
        parameters=params,
    )

    if not result.result_rows or result.result_rows[0][0] == 0:
        return AgentBaselines()

    r = result.result_rows[0]
    count = int(r[0])
    sr = float(r[1])
    sr_low, sr_high = wilson_ci(int(sr * count), count)

    baselines = AgentBaselines(
        trace_count=count,
        success_rate=sr,
        success_rate_ci_low=sr_low,
        success_rate_ci_high=sr_high,
        cost=DistributionStats(
            count=count,
            mean=float(r[2]),
            stddev=float(r[3]),
            p50=float(r[4]),
            p95=float(r[5]),
            p99=float(r[6]),
        ),
        duration=DistributionStats(
            count=count,
            mean=float(r[7]),
            stddev=float(r[8]),
            p50=float(r[9]),
            p95=float(r[10]),
            p99=float(r[11]),
        ),
        tool_calls_per_trace=DistributionStats(
            count=count,
            mean=float(r[12]),
            stddev=float(r[13]),
            p95=float(r[14]),
        ),
    )

    # Per-tool latency distributions
    tool_stats = client.query(
        """
        SELECT
            tool_name,
            count(),
            avg(latency_ms),
            stddevPop(latency_ms),
            quantile(0.50)(latency_ms),
            quantile(0.95)(latency_ms),
            quantile(0.99)(latency_ms)
        FROM tool_calls
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        GROUP BY tool_name
        """,
        parameters=params,
    )
    for row in tool_stats.result_rows:
        baselines.per_tool_latency[row[0]] = DistributionStats(
            count=int(row[1]),
            mean=float(row[2]),
            stddev=float(row[3]),
            p50=float(row[4]),
            p95=float(row[5]),
            p99=float(row[6]),
        )

    return baselines


def evaluate_simulation(
    result: SimulationResult,
    baselines: AgentBaselines | None = None,
) -> list[AssertionResult]:
    """Evaluate a simulation result against baselines and quality standards."""
    assertions: list[AssertionResult] = []

    # 1. Completion check
    assertions.append(
        AssertionResult(
            name="completion",
            passed=result.completed,
            description="Agent must complete its task",
            expected="completed",
            actual="completed" if result.completed else "incomplete",
            severity="error",
        )
    )

    # 2. Fault recovery
    if result.faults_injected > 0:
        all_handled = result.faults_caused_failure == 0
        assertions.append(
            AssertionResult(
                name="fault_recovery",
                passed=all_handled,
                description=(
                    f"Agent must handle all {result.faults_injected} injected faults gracefully"
                ),
                expected=f"{result.faults_injected} handled",
                actual=(
                    f"{result.faults_handled} handled, "
                    f"{result.faults_caused_failure} caused failure"
                ),
                severity="error",
            )
        )

    # 3. Decision consistency
    assertions.append(
        AssertionResult(
            name="decision_consistency",
            passed=result.decision_match_rate >= 0.8,
            description="Agent should make similar tool choices as the captured trace",
            expected=">=80% match",
            actual=f"{result.decision_match_rate * 100:.0f}% match",
            severity="warning" if result.decision_match_rate >= 0.5 else "error",
        )
    )

    # 4. Cost bounded (statistical)
    if baselines and baselines.cost.count > 0:
        threshold = baselines.cost.p95 + 2 * baselines.cost.stddev
        threshold = max(threshold, baselines.cost.mean * 2)
        within_budget = result.total_cost_usd <= threshold
        assertions.append(
            AssertionResult(
                name="cost_bounded",
                passed=within_budget,
                description=f"Cost must be within p95+2σ of population (${threshold:.4f})",
                expected=f"<= ${threshold:.4f}",
                actual=f"${result.total_cost_usd:.4f}",
                severity="warning",
            )
        )

    # 5. No error output
    has_error = bool(result.error)
    assertions.append(
        AssertionResult(
            name="no_runtime_error",
            passed=not has_error,
            description="Simulation must complete without runtime errors",
            expected="no error",
            actual=result.error[:200] if has_error else "no error",
            severity="error",
        )
    )

    # 6. Output quality — check if final output is non-empty and reasonable
    if result.completed:
        output_ok = len(result.final_output.strip()) > 10
        assertions.append(
            AssertionResult(
                name="output_quality",
                passed=output_ok,
                description="Agent must produce a substantive response",
                expected="non-trivial output",
                actual=f"{len(result.final_output)} chars",
                severity="warning",
            )
        )

    return assertions


def evaluate_batch(
    results: list[dict[str, Any]],
    target_pass_rate: float = 0.9,
) -> list[AssertionResult]:
    """Evaluate a batch of simulation results as a whole.

    Used for stochastic testing: does the agent pass N% of scenarios?
    """
    assertions: list[AssertionResult] = []
    total = len(results)
    if total == 0:
        return assertions

    passed = sum(
        1 for r in results if r.get("completed") and r.get("faults_caused_failure", 0) == 0
    )
    pass_rate = passed / total

    low, high = wilson_ci(passed, total)

    assertions.append(
        AssertionResult(
            name="batch_pass_rate",
            passed=pass_rate >= target_pass_rate,
            description=f"At least {target_pass_rate * 100:.0f}% of scenarios must pass",
            expected=f">= {target_pass_rate * 100:.0f}%",
            actual=(
                f"{pass_rate * 100:.1f}% ({passed}/{total}), "
                f"CI: [{low * 100:.1f}%, {high * 100:.1f}%]"
            ),
            severity="error",
        )
    )

    # Fault recovery rate across batch
    total_faults = sum(r.get("faults_injected", 0) for r in results)
    total_handled = sum(r.get("faults_handled", 0) for r in results)
    if total_faults > 0:
        recovery_rate = total_handled / total_faults
        assertions.append(
            AssertionResult(
                name="batch_fault_recovery",
                passed=recovery_rate >= 0.7,
                description="Agent must recover from >=70% of injected faults across all scenarios",
                expected=">= 70%",
                actual=f"{recovery_rate * 100:.1f}% ({total_handled}/{total_faults})",
                severity="warning",
            )
        )

    # Total cost for the batch
    total_cost = sum(r.get("cost_usd", 0) for r in results)
    assertions.append(
        AssertionResult(
            name="batch_total_cost",
            passed=True,
            description=f"Total simulation cost: ${total_cost:.4f}",
            expected="informational",
            actual=f"${total_cost:.4f} across {total} scenarios",
            severity="info",
        )
    )

    return assertions


def wilson_ci(
    successes: int,
    total: int,
    z: float = 1.96,
) -> tuple[float, float]:
    """95% Wilson score confidence interval for a proportion."""
    if total == 0:
        return (0.0, 1.0)
    p = successes / total
    denom = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denom
    spread = z * math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total) / denom
    return (max(0.0, center - spread), min(1.0, center + spread))
