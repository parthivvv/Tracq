"""Root Cause Analysis Agent.

Examines failed traces, queries ClickHouse for patterns, consults the
World Model for temporal context, and produces structured root cause
reports with suggested fixes.

Tools:
- query_failed_traces: Find recent failures for an agent
- get_trace_detail: Get full detail of a specific trace
- query_error_patterns: Find recurring error patterns across tools
- query_world_model: Semantic search over the knowledge graph
- get_fault_taxonomy: Get structured fault data from production
- get_tool_profile: Get stats for a specific tool
"""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from app.services.agents.base import TracqAgent

logger = logging.getLogger("tracq.agents.root_cause")


class RootCauseAgent(TracqAgent):
    """Analyzes test failures and production errors to find root causes.

    Given a failed trace or test result, this agent:
    1. Fetches the full trace and tool call details
    2. Queries ClickHouse for similar historical failures
    3. Checks the World Model for temporal patterns
    4. Correlates across tools to find cascading failures
    5. Produces a structured root cause report
    """

    name = "root_cause_agent"
    model = "claude-sonnet-4-20250514"
    max_iterations = 20
    max_cost_usd = 1.00

    system_prompt = """\
You are a root cause analysis agent for AI agent failures. You have access \
to production trace data, error patterns, and a temporal knowledge graph.

Your job is to analyze failures and produce a structured root cause report.

APPROACH:
1. Start by fetching the failed trace details to understand what happened.
2. Look at the tool calls — which ones failed? What were the error codes?
3. Query error patterns to see if this is a recurring issue or a new one.
4. Check the World Model for temporal context — did this tool start \
   failing recently? Was there a deployment or config change?
5. Look for cascading failures — did one tool failure cause another?
6. Correlate with fault taxonomy to understand the failure class.

OUTPUT FORMAT:
Return a JSON object with this structure:
{
  "root_cause": {
    "summary": "One-sentence root cause",
    "category": "tool_failure|llm_error|timeout|rate_limit|data_issue|config_error|cascading_failure|unknown",
    "confidence": 0.0-1.0,
    "details": "2-3 paragraph detailed analysis"
  },
  "affected_tools": [
    {"tool": "name", "error": "what happened", "frequency": "how often"}
  ],
  "timeline": [
    {"event": "description", "evidence": "what data shows this"}
  ],
  "suggested_fixes": [
    {"fix": "description", "priority": "high|medium|low", "effort": "small|medium|large"}
  ],
  "similar_incidents": [
    {"trace_id": "id", "similarity": "why it's similar", "resolution": "how it was resolved if known"}
  ],
  "risk_assessment": {
    "severity": "critical|high|medium|low",
    "blast_radius": "description of impact scope",
    "recurrence_likelihood": "high|medium|low"
  }
}

Be thorough but efficient. Use tools strategically — don't query everything, \
focus on what the evidence points to. If you find the root cause early, \
stop investigating and report."""

    def __init__(self, org_id: UUID, agent_id: UUID) -> None:
        self._org_id = org_id
        self._agent_id = agent_id
        super().__init__()

    def _setup_tools(self) -> None:
        self.register_tool(
            name="query_failed_traces",
            description=(
                "Query ClickHouse for recent failed traces. "
                "Returns trace_id, status, duration_ms, tool_call_count, "
                "error info, and timestamps. Use to find patterns."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "hours_back": {
                        "type": "integer",
                        "description": "How many hours back to search (default 24)",
                        "default": 24,
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max results (default 20)",
                        "default": 20,
                    },
                    "status_filter": {
                        "type": "string",
                        "description": "Filter by status: 'error', 'timeout', or 'all'",
                        "default": "all",
                    },
                },
            },
            handler=self._query_failed_traces,
        )

        self.register_tool(
            name="get_trace_detail",
            description=(
                "Get full details of a specific trace including all tool calls, "
                "LLM calls, inputs, outputs, errors, and timing."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "trace_id": {
                        "type": "string",
                        "description": "The trace ID to look up",
                    },
                },
                "required": ["trace_id"],
            },
            handler=self._get_trace_detail,
        )

        self.register_tool(
            name="query_error_patterns",
            description=(
                "Find recurring error patterns across tools. Groups errors by "
                "tool name, status code, and error message with frequencies. "
                "Use to determine if a failure is systemic or isolated."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tool_name": {
                        "type": "string",
                        "description": "Filter to a specific tool (optional)",
                    },
                    "hours_back": {
                        "type": "integer",
                        "description": "How many hours back to search",
                        "default": 72,
                    },
                    "min_count": {
                        "type": "integer",
                        "description": "Minimum occurrence count to include",
                        "default": 2,
                    },
                },
            },
            handler=self._query_error_patterns,
        )

        self.register_tool(
            name="query_world_model",
            description=(
                "Semantic search over the temporal knowledge graph. "
                "Use natural language queries to find historical context, "
                "behavior changes, and causal relationships."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language query about agent behavior or failures",
                    },
                },
                "required": ["query"],
            },
            handler=self._query_world_model,
        )

        self.register_tool(
            name="get_fault_taxonomy",
            description=(
                "Get structured fault data from production. Shows per-tool "
                "fault types with frequencies, status codes, and p95 latencies. "
                "Deterministic — based on actual ClickHouse data."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=self._get_fault_taxonomy,
        )

        self.register_tool(
            name="get_tool_profile",
            description=(
                "Get detailed stats for a specific tool: call count, avg/p95 latency, "
                "error rate, common errors. Use to assess tool health."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tool_name": {
                        "type": "string",
                        "description": "The tool name to profile",
                    },
                },
                "required": ["tool_name"],
            },
            handler=self._get_tool_profile,
        )

        self.register_tool(
            name="check_error_timeline",
            description=(
                "Get a time-bucketed view of errors for a tool over the last N hours. "
                "Shows when errors started spiking. Use to correlate with deployments."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tool_name": {
                        "type": "string",
                        "description": "Tool to check",
                    },
                    "hours_back": {
                        "type": "integer",
                        "description": "How many hours back",
                        "default": 48,
                    },
                    "bucket_hours": {
                        "type": "integer",
                        "description": "Size of each time bucket in hours",
                        "default": 1,
                    },
                },
                "required": ["tool_name"],
            },
            handler=self._check_error_timeline,
        )

    # --- Tool handlers ---

    async def _query_failed_traces(
        self,
        hours_back: int = 24,
        limit: int = 20,
        status_filter: str = "all",
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "hours": hours_back,
            "lim": limit,
        }

        status_clause = ""
        if status_filter == "error":
            status_clause = "AND status = 'error'"
        elif status_filter == "timeout":
            status_clause = "AND status = 'timeout'"
        else:
            status_clause = "AND status != 'ok'"

        result = client.query(
            f"""
            SELECT
                trace_id, status, duration_ms, tool_call_count,
                input_preview, output_preview, started_at
            FROM traces
            WHERE org_id = {{org_id:UUID}}
              AND agent_id = {{agent_id:UUID}}
              AND started_at > now() - INTERVAL {{hours:UInt32}} HOUR
              {status_clause}
            ORDER BY started_at DESC
            LIMIT {{lim:UInt32}}
            """,
            parameters=params,
        )

        return [
            {
                "trace_id": str(r[0]),
                "status": str(r[1]),
                "duration_ms": int(r[2]),
                "tool_call_count": int(r[3]),
                "input_preview": str(r[4])[:200],
                "output_preview": str(r[5])[:200],
                "started_at": str(r[6]),
            }
            for r in result.result_rows
        ]

    async def _get_trace_detail(self, trace_id: str) -> dict[str, Any]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "trace_id": trace_id,
        }

        # Get trace
        trace_result = client.query(
            """
            SELECT
                trace_id, status, duration_ms, total_cost_usd,
                tool_call_count, llm_call_count,
                input_preview, output_preview,
                system_prompt, started_at, ended_at
            FROM traces
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND trace_id = {trace_id:String}
            LIMIT 1
            """,
            parameters=params,
        )

        if not trace_result.result_rows:
            return {"error": f"Trace {trace_id} not found"}

        t = trace_result.result_rows[0]
        trace_info = {
            "trace_id": str(t[0]),
            "status": str(t[1]),
            "duration_ms": int(t[2]),
            "total_cost_usd": float(t[3]),
            "tool_call_count": int(t[4]),
            "llm_call_count": int(t[5]),
            "input_preview": str(t[6])[:500],
            "output_preview": str(t[7])[:500],
            "system_prompt": str(t[8])[:500],
            "started_at": str(t[9]),
            "ended_at": str(t[10]),
        }

        # Get tool calls
        tc_result = client.query(
            """
            SELECT
                tool_name, status_code, error, latency_ms,
                input_data, output_data, started_at
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND trace_id = {trace_id:String}
            ORDER BY started_at
            """,
            parameters=params,
        )

        tool_calls = [
            {
                "tool_name": str(r[0]),
                "status_code": int(r[1]),
                "error": str(r[2])[:300],
                "latency_ms": int(r[3]),
                "input_data": str(r[4])[:300],
                "output_data": str(r[5])[:300],
                "started_at": str(r[6]),
            }
            for r in tc_result.result_rows
        ]

        # Get LLM calls
        llm_result = client.query(
            """
            SELECT
                model, prompt_tokens, completion_tokens,
                cost_usd, latency_ms, stop_reason, started_at
            FROM llm_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND trace_id = {trace_id:String}
            ORDER BY started_at
            """,
            parameters=params,
        )

        llm_calls = [
            {
                "model": str(r[0]),
                "prompt_tokens": int(r[1]),
                "completion_tokens": int(r[2]),
                "cost_usd": float(r[3]),
                "latency_ms": int(r[4]),
                "stop_reason": str(r[5]),
                "started_at": str(r[6]),
            }
            for r in llm_result.result_rows
        ]

        return {
            "trace": trace_info,
            "tool_calls": tool_calls,
            "llm_calls": llm_calls,
        }

    async def _query_error_patterns(
        self,
        tool_name: str | None = None,
        hours_back: int = 72,
        min_count: int = 2,
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params: dict[str, Any] = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "hours": hours_back,
            "min_count": min_count,
        }

        tool_filter = ""
        if tool_name:
            tool_filter = "AND tool_name = {tool_name:String}"
            params["tool_name"] = tool_name

        result = client.query(
            f"""
            SELECT
                tool_name, status_code, error,
                count() as cnt,
                min(started_at) as first_seen,
                max(started_at) as last_seen,
                avg(latency_ms) as avg_latency
            FROM tool_calls
            WHERE org_id = {{org_id:UUID}}
              AND agent_id = {{agent_id:UUID}}
              AND (status_code >= 400 OR error != '')
              AND started_at > now() - INTERVAL {{hours:UInt32}} HOUR
              {tool_filter}
            GROUP BY tool_name, status_code, error
            HAVING cnt >= {{min_count:UInt32}}
            ORDER BY cnt DESC
            LIMIT 50
            """,
            parameters=params,
        )

        return [
            {
                "tool_name": str(r[0]),
                "status_code": int(r[1]),
                "error": str(r[2])[:200],
                "count": int(r[3]),
                "first_seen": str(r[4]),
                "last_seen": str(r[5]),
                "avg_latency_ms": round(float(r[6])),
            }
            for r in result.result_rows
        ]

    async def _query_world_model(self, query: str) -> list[dict[str, Any]]:
        try:
            from app.services.world_model import query_agent_behavior

            results = await query_agent_behavior(
                org_id=self._org_id,
                agent_id=self._agent_id,
                query=query,
            )
            return results
        except Exception as e:
            return [{"error": f"World Model query failed: {e}"}]

    async def _get_fault_taxonomy(self) -> dict[str, list[dict[str, Any]]]:
        from app.services.fault_taxonomy import get_fault_taxonomy

        return get_fault_taxonomy(self._org_id, self._agent_id)

    async def _get_tool_profile(self, tool_name: str) -> dict[str, Any]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "tool_name": tool_name,
        }

        result = client.query(
            """
            SELECT
                count() as cnt,
                avg(latency_ms) as avg_lat,
                quantile(0.95)(latency_ms) as p95_lat,
                quantile(0.99)(latency_ms) as p99_lat,
                countIf(status_code >= 400) as error_count,
                countIf(status_code >= 400) / count() as error_rate,
                min(started_at) as first_seen,
                max(started_at) as last_seen
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND tool_name = {tool_name:String}
              AND started_at > now() - INTERVAL 30 DAY
            """,
            parameters=params,
        )

        if not result.result_rows or result.result_rows[0][0] == 0:
            return {"error": f"No data for tool '{tool_name}'"}

        r = result.result_rows[0]
        return {
            "tool_name": tool_name,
            "total_calls": int(r[0]),
            "avg_latency_ms": round(float(r[1])),
            "p95_latency_ms": round(float(r[2])),
            "p99_latency_ms": round(float(r[3])),
            "error_count": int(r[4]),
            "error_rate": round(float(r[5]), 4),
            "first_seen": str(r[6]),
            "last_seen": str(r[7]),
        }

    async def _check_error_timeline(
        self,
        tool_name: str,
        hours_back: int = 48,
        bucket_hours: int = 1,
    ) -> list[dict[str, Any]]:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        params = {
            "org_id": str(self._org_id),
            "agent_id": str(self._agent_id),
            "tool_name": tool_name,
            "hours": hours_back,
            "bucket": bucket_hours,
        }

        result = client.query(
            """
            SELECT
                toStartOfInterval(started_at, INTERVAL {bucket:UInt32} HOUR) as bucket_start,
                count() as total_calls,
                countIf(status_code >= 400) as errors,
                countIf(status_code >= 400) / count() as error_rate,
                avg(latency_ms) as avg_latency
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND tool_name = {tool_name:String}
              AND started_at > now() - INTERVAL {hours:UInt32} HOUR
            GROUP BY bucket_start
            ORDER BY bucket_start
            """,
            parameters=params,
        )

        return [
            {
                "bucket_start": str(r[0]),
                "total_calls": int(r[1]),
                "errors": int(r[2]),
                "error_rate": round(float(r[3]), 4),
                "avg_latency_ms": round(float(r[4])),
            }
            for r in result.result_rows
        ]
