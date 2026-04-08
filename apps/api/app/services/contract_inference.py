from __future__ import annotations

from uuid import UUID

import yaml
from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse


def infer_contract_from_traces(org_id: UUID, agent_id: UUID) -> dict:
    """Analyze traces for an agent and infer an agent.yaml contract.

    Returns a dict matching the AgentContract Pydantic schema from
    packages/contracts, plus inference metadata.
    """
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "agent_id": str(agent_id)}

    trace_stats = _get_trace_stats(client, params)
    if trace_stats["count"] == 0:
        return _empty_contract(agent_id)

    tools = _infer_tools(client, params)
    llm_config = _infer_llm_config(client, params)
    budget = _infer_budget(trace_stats, llm_config)
    slos = _infer_slos(trace_stats)
    routing = _infer_routing(trace_stats)

    contract = {
        "version": "1.0",
        "name": f"agent-{str(agent_id)[:8]}",
        "description": f"Auto-inferred from {trace_stats['count']} traces",
        "tools": tools,
        "llm": llm_config,
        "budget": budget,
        "slos": slos,
        "routing": routing,
        "memory": {"type": "conversation", "max_context_tokens": 32000, "persistence": "session"},
    }

    return {
        "contract": contract,
        "yaml_content": yaml.dump(contract, default_flow_style=False, sort_keys=False),
        "trace_count": trace_stats["count"],
    }


def _get_trace_stats(client: Client, params: dict) -> dict:
    result = client.query(
        """
        SELECT
            count() as cnt,
            avg(duration_ms) as avg_duration,
            quantile(0.95)(duration_ms) as p95_duration,
            avg(total_cost_usd) as avg_cost,
            quantile(0.95)(total_cost_usd) as p95_cost,
            max(total_cost_usd) as max_cost,
            avg(tool_call_count) as avg_tools,
            max(tool_call_count) as max_tools,
            avg(llm_call_count) as avg_llm_calls,
            countIf(status = 'ok') / count() as success_rate,
            stddevPop(total_cost_usd) as cost_stddev,
            stddevPop(duration_ms) as duration_stddev
        FROM traces
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        """,
        parameters=params,
    )
    if not result.result_rows or result.result_rows[0][0] == 0:
        return {"count": 0}

    r = result.result_rows[0]
    return {
        "count": r[0],
        "avg_duration_ms": float(r[1]),
        "p95_duration_ms": float(r[2]),
        "avg_cost_usd": float(r[3]),
        "p95_cost_usd": float(r[4]),
        "max_cost_usd": float(r[5]),
        "avg_tool_calls": float(r[6]),
        "max_tool_calls": int(r[7]),
        "avg_llm_calls": float(r[8]),
        "success_rate": float(r[9]),
        "cost_stddev": float(r[10]),
        "duration_stddev": float(r[11]),
    }


def _infer_tools(client: Client, params: dict) -> list[dict]:
    result = client.query(
        """
        SELECT
            tool_name,
            count() as call_count,
            avg(latency_ms) as avg_latency,
            quantile(0.95)(latency_ms) as p95_latency,
            countIf(status_code >= 400) / count() as error_rate,
            sum(cost_usd) as total_cost
        FROM tool_calls
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        GROUP BY tool_name
        ORDER BY call_count DESC
        """,
        parameters=params,
    )

    tools = []
    for row in result.result_rows:
        tool_name = row[0]
        call_count = row[1]
        p95_latency = float(row[3])

        timeout_ms = int(p95_latency * 2)
        timeout_ms = max(timeout_ms, 1000)
        timeout_ms = min(timeout_ms, 30000)

        rate_limit = _estimate_rate_limit(call_count)

        tools.append(
            {
                "name": tool_name,
                "permissions": ["read"],
                "rate_limit": rate_limit,
                "timeout_ms": timeout_ms,
                "requires_approval": False,
            }
        )

    return tools


def _infer_llm_config(client: Client, params: dict) -> dict:
    result = client.query(
        """
        SELECT
            provider,
            model,
            avg(total_tokens) as avg_tokens,
            max(total_tokens) as max_tokens,
            count() as call_count,
            avg(cost_usd) as avg_cost
        FROM llm_calls
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        GROUP BY provider, model
        ORDER BY call_count DESC
        """,
        parameters=params,
    )

    providers = set()
    models = []
    max_tokens = 4096
    max_calls = 0

    for row in result.result_rows:
        providers.add(row[0])
        models.append(row[1])
        max_tokens = max(max_tokens, int(row[3]))
        max_calls += row[4]

    return {
        "providers": sorted(providers),
        "models": models[:5],
        "max_tokens_per_call": min(max_tokens, 128000),
        "max_calls_per_trace": max(int(max_calls * 1.5), 10),
    }


def _infer_budget(trace_stats: dict, llm_config: dict) -> dict:
    avg_cost = trace_stats["avg_cost_usd"]
    p95_cost = trace_stats["p95_cost_usd"]
    max_cost = trace_stats["max_cost_usd"]

    max_per_trace = round(max(p95_cost * 1.5, max_cost * 1.2), 2)
    max_per_trace = max(max_per_trace, 0.10)

    estimated_monthly = round(avg_cost * trace_stats["count"] * 4, 2)

    return {
        "max_cost_per_trace_usd": max_per_trace,
        "max_monthly_spend_usd": max(estimated_monthly * 1.5, 100.0),
        "alert_threshold_pct": 80,
    }


def _infer_slos(trace_stats: dict) -> dict:
    success_rate = trace_stats["success_rate"]
    sr_target = round(max(success_rate - 0.02, 0.80), 3)
    cost_ratio = trace_stats.get("cost_stddev", 0.01) / max(trace_stats["avg_cost_usd"], 0.001)
    sr_variance = round(min(cost_ratio, 0.05), 3)

    p95_latency = trace_stats["p95_duration_ms"]
    latency_target = int(p95_latency * 1.2)

    cost_target = round(trace_stats["avg_cost_usd"] * 1.1, 4)

    return {
        "success_rate": {
            "target": sr_target,
            "variance_band": max(sr_variance, 0.01),
            "window": "7d",
        },
        "p95_latency_ms": {
            "target": latency_target,
            "window": "7d",
        },
        "cost_per_success_usd": {
            "target": max(cost_target, 0.01),
            "variance_band": 0.05,
            "window": "7d",
        },
    }


def _infer_routing(trace_stats: dict) -> dict:
    max_steps = max(trace_stats["max_tool_calls"] + int(trace_stats["avg_llm_calls"]), 5)
    return {
        "max_steps": min(max_steps * 2, 50),
        "max_parallel_tool_calls": 3,
        "allowed_patterns": ["sequential", "parallel", "conditional"],
        "forbidden_patterns": ["infinite_loop", "unbounded_recursion"],
    }


def _estimate_rate_limit(call_count: int) -> str:
    if call_count > 1000:
        return "200/min"
    if call_count > 100:
        return "100/min"
    return "50/min"


def _empty_contract(agent_id: UUID) -> dict:
    contract = {
        "version": "1.0",
        "name": f"agent-{str(agent_id)[:8]}",
        "description": "No traces available — empty contract",
        "tools": [],
        "llm": {
            "providers": [],
            "models": [],
            "max_tokens_per_call": 4096,
            "max_calls_per_trace": 25,
        },
        "budget": {
            "max_cost_per_trace_usd": 1.0,
            "max_monthly_spend_usd": 1000.0,
            "alert_threshold_pct": 80,
        },
        "slos": {},
        "routing": {"max_steps": 15, "max_parallel_tool_calls": 3},
        "memory": {"type": "conversation", "max_context_tokens": 32000, "persistence": "session"},
    }
    return {
        "contract": contract,
        "yaml_content": yaml.dump(contract, default_flow_style=False, sort_keys=False),
        "trace_count": 0,
    }
