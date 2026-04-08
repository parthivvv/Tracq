"""TraceForge: Compiles production traces into replayable regression tests.

This is log.run's core moat. Every production failure, anomaly, or cost spike
becomes a chaos-tested regression test that runs on every PR.
"""

from __future__ import annotations

import json
from uuid import UUID

from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse
from app.services.fault_taxonomy import get_fault_taxonomy, _status_to_fault_type


def compile_test_from_trace(org_id: UUID, trace_id: str) -> dict:
    """Extract full state from a trace and compile into a test case.

    Returns a dict with:
      - captured_state: full replay inputs (tool calls, llm calls, routing)
      - assertions: auto-generated assertions based on trace outcome
      - name: human-readable test name
      - description: what this test verifies
    """
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "trace_id": trace_id}

    trace = _get_trace(client, params)
    if not trace:
        return {"error": f"Trace {trace_id} not found"}

    tool_calls = _get_tool_calls(client, params)
    llm_calls = _get_llm_calls(client, params)
    spans = _get_spans(client, params)

    captured_state = {
        "trace_id": trace_id,
        "input_preview": trace["input_preview"],
        "output_preview": trace["output_preview"],
        "full_input": trace.get("full_input", trace["input_preview"]),
        "full_output": trace.get("full_output", trace["output_preview"]),
        "system_prompt": trace.get("system_prompt", ""),
        "tool_definitions": _safe_json(trace.get("tool_definitions", "[]")),
        "metadata": _safe_json(trace["metadata"]),
        "tool_call_sequence": [
            {
                "step": i + 1,
                "tool_name": tc["tool_name"],
                "input_data": _safe_json(tc["input_data"]),
                "expected_output": _safe_json(tc["output_data"]),
                "expected_status_code": tc["status_code"],
                "expected_latency_ms": tc["latency_ms"],
            }
            for i, tc in enumerate(tool_calls)
        ],
        "llm_call_sequence": [
            {
                "step": i + 1,
                "provider": lc["provider"],
                "model": lc["model"],
                "prompt_tokens": lc["prompt_tokens"],
                "completion_tokens": lc["completion_tokens"],
                "cost_usd": lc["cost_usd"],
            }
            for i, lc in enumerate(llm_calls)
        ],
        "span_tree": _build_span_tree(spans),
        "total_duration_ms": trace["duration_ms"],
        "total_cost_usd": trace["total_cost_usd"],
        "final_status": trace["status"],
    }

    assertions = _generate_assertions(trace, tool_calls, llm_calls)
    is_failure = trace["status"] != "ok"

    name_prefix = "regression" if is_failure else "baseline"
    tool_names = [tc["tool_name"] for tc in tool_calls[:3]]
    name = f"{name_prefix}_{'-'.join(tool_names)}_{trace_id[:8]}"

    description_parts = []
    if is_failure:
        failed_tools = [tc for tc in tool_calls if tc["status_code"] >= 400]
        if failed_tools:
            description_parts.append(
                f"Tool '{failed_tools[0]['tool_name']}' returned {failed_tools[0]['status_code']}"
            )
        description_parts.append(f"Trace ended with status={trace['status']}")
    else:
        description_parts.append(
            f"Baseline: {len(tool_calls)} tool calls, {len(llm_calls)} LLM calls"
        )
    cost = trace["total_cost_usd"]
    description_parts.append(f"Duration: {trace['duration_ms']}ms, Cost: ${cost:.4f}")

    # Extract agent_id from trace for fault taxonomy lookup
    agent_id_from_trace = None
    try:
        trace_for_agent = client.query(
            """
            SELECT agent_id FROM traces
            WHERE org_id = {org_id:UUID} AND trace_id = {trace_id:String}
            LIMIT 1
            """,
            parameters=params,
        )
        if trace_for_agent.result_rows:
            agent_id_from_trace = trace_for_agent.result_rows[0][0]
    except Exception:
        pass

    return {
        "name": name,
        "description": ". ".join(description_parts),
        "source_trace_id": trace_id,
        "captured_state": captured_state,
        "assertions": assertions,
        "chaos_config": _build_chaos_config(
            is_failure,
            captured_state["tool_call_sequence"],
            org_id=org_id,
            agent_id=agent_id_from_trace,
        ),
    }


def detect_regression_candidates(org_id: UUID, agent_id: UUID) -> list[dict]:
    """Find traces that should become regression tests.

    Detects: failures, tool errors, cost spikes, latency anomalies.
    """
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "agent_id": str(agent_id)}

    candidates = []

    failures = client.query(
        """
        SELECT trace_id, name, status, duration_ms, total_cost_usd,
               tool_call_count, started_at
        FROM traces
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
          AND status != 'ok'
        ORDER BY started_at DESC
        LIMIT 50
        """,
        parameters=params,
    )
    for row in failures.result_rows:
        candidates.append(
            {
                "trace_id": row[0],
                "reason": "failure",
                "detail": f"Status: {row[2]}",
                "severity": "high",
                "started_at": str(row[6]),
            }
        )

    cost_anomalies = client.query(
        """
        SELECT t.trace_id, t.name, t.total_cost_usd, t.started_at,
               stats.avg_cost, stats.stddev_cost
        FROM traces t
        CROSS JOIN (
            SELECT avg(total_cost_usd) as avg_cost,
                   stddevPop(total_cost_usd) as stddev_cost
            FROM traces
            WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
        ) stats
        WHERE t.org_id = {org_id:UUID} AND t.agent_id = {agent_id:UUID}
          AND t.total_cost_usd > stats.avg_cost + 2 * stats.stddev_cost
          AND stats.stddev_cost > 0
        ORDER BY t.started_at DESC
        LIMIT 20
        """,
        parameters=params,
    )
    for row in cost_anomalies.result_rows:
        candidates.append(
            {
                "trace_id": row[0],
                "reason": "cost_spike",
                "detail": f"Cost ${row[2]:.4f} (avg ${row[4]:.4f}, +{row[5]:.4f} stddev)",
                "severity": "medium",
                "started_at": str(row[3]),
            }
        )

    tool_errors = client.query(
        """
        SELECT DISTINCT trace_id
        FROM tool_calls
        WHERE org_id = {org_id:UUID} AND agent_id = {agent_id:UUID}
          AND status_code >= 400
        ORDER BY started_at DESC
        LIMIT 30
        """,
        parameters=params,
    )
    existing_ids = {c["trace_id"] for c in candidates}
    for row in tool_errors.result_rows:
        if row[0] not in existing_ids:
            candidates.append(
                {
                    "trace_id": row[0],
                    "reason": "tool_error",
                    "detail": "One or more tool calls returned error status",
                    "severity": "medium",
                }
            )

    return candidates


def _get_trace(client: Client, params: dict) -> dict | None:
    result = client.query(
        """
        SELECT trace_id, name, status, started_at, ended_at,
               duration_ms, total_cost_usd, total_tokens,
               tool_call_count, llm_call_count,
               input_preview, output_preview, metadata,
               system_prompt, tool_definitions,
               full_input, full_output
        FROM traces
        WHERE org_id = {org_id:UUID} AND trace_id = {trace_id:String}
        LIMIT 1
        """,
        parameters=params,
    )
    if not result.result_rows:
        return None
    cols = [
        "trace_id",
        "name",
        "status",
        "started_at",
        "ended_at",
        "duration_ms",
        "total_cost_usd",
        "total_tokens",
        "tool_call_count",
        "llm_call_count",
        "input_preview",
        "output_preview",
        "metadata",
        "system_prompt",
        "tool_definitions",
        "full_input",
        "full_output",
    ]
    row = result.result_rows[0]
    return {col: _coerce(val) for col, val in zip(cols, row, strict=True)}


def _get_tool_calls(client: Client, params: dict) -> list[dict]:
    result = client.query(
        """
        SELECT tool_name, input_data, output_data,
               status_code, error, latency_ms, cost_usd, started_at
        FROM tool_calls
        WHERE org_id = {org_id:UUID} AND trace_id = {trace_id:String}
        ORDER BY started_at
        """,
        parameters=params,
    )
    cols = [
        "tool_name",
        "input_data",
        "output_data",
        "status_code",
        "error",
        "latency_ms",
        "cost_usd",
        "started_at",
    ]
    return [
        {col: _coerce(val) for col, val in zip(cols, row, strict=True)}
        for row in result.result_rows
    ]


def _get_llm_calls(client: Client, params: dict) -> list[dict]:
    result = client.query(
        """
        SELECT provider, model, prompt_tokens, completion_tokens,
               total_tokens, cost_usd, latency_ms, started_at
        FROM llm_calls
        WHERE org_id = {org_id:UUID} AND trace_id = {trace_id:String}
        ORDER BY started_at
        """,
        parameters=params,
    )
    cols = [
        "provider",
        "model",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "cost_usd",
        "latency_ms",
        "started_at",
    ]
    return [
        {col: _coerce(val) for col, val in zip(cols, row, strict=True)}
        for row in result.result_rows
    ]


def _get_spans(client: Client, params: dict) -> list[dict]:
    result = client.query(
        """
        SELECT span_id, parent_span_id, name, kind, status,
               started_at, ended_at, duration_ms
        FROM spans
        WHERE org_id = {org_id:UUID} AND trace_id = {trace_id:String}
        ORDER BY started_at
        """,
        parameters=params,
    )
    cols = [
        "span_id",
        "parent_span_id",
        "name",
        "kind",
        "status",
        "started_at",
        "ended_at",
        "duration_ms",
    ]
    return [
        {col: _coerce(val) for col, val in zip(cols, row, strict=True)}
        for row in result.result_rows
    ]


def _build_span_tree(spans: list[dict]) -> list[dict]:
    """Flatten spans into a tree structure for replay."""
    return [
        {
            "span_id": s["span_id"],
            "parent": s["parent_span_id"] or None,
            "name": s["name"],
            "kind": s["kind"],
            "duration_ms": s["duration_ms"],
        }
        for s in spans
    ]


def _generate_assertions(
    trace: dict,
    tool_calls: list[dict],
    llm_calls: list[dict],
) -> list[dict]:
    """Auto-generate assertions based on trace behavior."""
    assertions = []

    assertions.append(
        {
            "type": "status",
            "expected": trace["status"],
            "description": f"Trace must end with status={trace['status']}",
        }
    )

    assertions.append(
        {
            "type": "max_cost",
            "max_usd": round(trace["total_cost_usd"] * 1.5, 4),
            "description": f"Cost must not exceed 1.5x baseline (${trace['total_cost_usd']:.4f})",
        }
    )

    assertions.append(
        {
            "type": "max_duration",
            "max_ms": int(trace["duration_ms"] * 2),
            "description": f"Duration must not exceed 2x baseline ({trace['duration_ms']}ms)",
        }
    )

    assertions.append(
        {
            "type": "max_steps",
            "max": len(tool_calls) + len(llm_calls) + 5,
            "description": "Total steps must not exceed baseline + 5",
        }
    )

    assertions.append(
        {
            "type": "tool_sequence",
            "expected_tools": [tc["tool_name"] for tc in tool_calls],
            "mode": "ordered",
            "description": "Agent must call the same tools in the same order",
        }
    )

    # Expected output comparison — the agent should produce similar output
    expected_output = trace.get("full_output") or trace.get("output_preview", "")
    if expected_output and len(expected_output.strip()) > 10:
        assertions.append(
            {
                "type": "output_similarity",
                "expected_output": expected_output[:2000],
                "min_similarity": 0.6,
                "description": "Agent output must be semantically similar to captured output",
            }
        )

    failed_tools = [tc for tc in tool_calls if tc["status_code"] >= 400]
    if trace["status"] == "ok" and not failed_tools:
        assertions.append(
            {
                "type": "no_tool_errors",
                "description": "No tool calls should return error status",
            }
        )

    return assertions


def _build_chaos_config(
    is_failure: bool,
    tool_call_sequence: list[dict] | None = None,
    org_id: UUID | None = None,
    agent_id: UUID | None = None,
) -> dict:
    """Generate chaos config from actual production failure data.

    For failures: injects the EXACT fault that caused the failure
    (e.g., if search returned 429, the test injects rate_limit on search).

    For baselines: queries the fault taxonomy for production-observed
    faults and applies them to matching tools.
    """
    if is_failure and tool_call_sequence:
        # Extract real faults from the failed tool calls
        targeted_faults = []
        for entry in tool_call_sequence:
            status_code = entry.get("expected_status_code", 200)
            if status_code >= 400:
                fault_type = _status_to_fault_type(
                    status_code,
                    str(entry.get("expected_output", {}).get("error", "")),
                )
                targeted_faults.append(
                    {
                        "tool_name": entry["tool_name"],
                        "fault_type": fault_type,
                        "parameters": {
                            "status_code": status_code,
                            "latency_ms": entry.get("expected_latency_ms", 0),
                        },
                    }
                )

        if targeted_faults:
            return {
                "profile": "regression-chaos",
                "description": (
                    f"Injects {len(targeted_faults)} production-observed fault(s): "
                    + ", ".join(
                        f"{f['tool_name']}→{f['fault_type']}"
                        for f in targeted_faults
                    )
                ),
                "targeted_faults": targeted_faults,
            }

        # Failure trace but no tool errors — replay exact
        return {
            "profile": "replay-exact",
            "description": "Replay with exact captured responses (trace-level failure, no tool faults)",
            "targeted_faults": [],
        }

    # Baseline: use production fault taxonomy if available
    targeted_faults = []
    if org_id and agent_id and tool_call_sequence:
        try:
            taxonomy = get_fault_taxonomy(org_id, agent_id)
            tool_names_in_trace = {
                entry["tool_name"] for entry in tool_call_sequence
            }

            for tool_name in tool_names_in_trace:
                tool_faults = taxonomy.get(tool_name, [])
                if tool_faults:
                    # Use the most frequent production fault for this tool
                    top_fault = tool_faults[0]
                    targeted_faults.append(
                        {
                            "tool_name": tool_name,
                            "fault_type": top_fault["fault_type"],
                            "parameters": top_fault.get("parameters", {}),
                        }
                    )
        except Exception:
            pass  # Fall through to generic faults

    # If no taxonomy data, apply generic resilience faults
    if not targeted_faults and tool_call_sequence:
        for entry in tool_call_sequence:
            targeted_faults.append(
                {
                    "tool_name": entry["tool_name"],
                    "fault_type": "server_error",
                    "parameters": {"status_code": 500},
                }
            )

    return {
        "profile": "production-like",
        "description": (
            f"Production-observed faults for {len(targeted_faults)} tool(s)"
            if targeted_faults
            else "Baseline replay with no faults"
        ),
        "targeted_faults": targeted_faults,
    }


def _safe_json(val: str | dict) -> dict:
    if isinstance(val, dict):
        return val
    try:
        return json.loads(val)
    except (json.JSONDecodeError, TypeError):
        return {"raw": str(val)}


def _coerce(val: object) -> object:
    """Convert non-serializable types to primitives."""
    if isinstance(val, (str, int, float, bool, type(None))):
        return val
    return str(val)
