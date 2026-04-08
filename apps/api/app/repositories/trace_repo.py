from __future__ import annotations

import json
from uuid import UUID

from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse
from app.schemas.traces import LLMCallCreate, SpanCreate, ToolCallCreate, TraceCreate

TRACE_LIST_COLUMNS = [
    "trace_id",
    "agent_id",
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
]

TRACE_DETAIL_COLUMNS = [
    "trace_id",
    "org_id",
    "agent_id",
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
]


class TraceRepository:
    def __init__(self, org_id: UUID):
        self.org_id = org_id
        self.client: Client = get_clickhouse()

    def insert_trace(self, trace: TraceCreate) -> None:
        duration_ms = int((trace.ended_at - trace.started_at).total_seconds() * 1000)
        total_cost = sum(tc.cost_usd for tc in trace.tool_calls) + sum(
            lc.cost_usd for lc in trace.llm_calls
        )
        total_tokens = sum(lc.total_tokens for lc in trace.llm_calls)

        self.client.insert(
            "traces",
            [
                [
                    trace.trace_id,
                    str(self.org_id),
                    str(trace.agent_id),
                    trace.name,
                    trace.status,
                    trace.started_at,
                    trace.ended_at,
                    duration_ms,
                    total_cost,
                    total_tokens,
                    len(trace.tool_calls),
                    len(trace.llm_calls),
                    trace.input_preview[:500],
                    trace.output_preview[:500],
                    json.dumps(trace.metadata),
                    trace.session_id,
                    trace.conversation_turn,
                    trace.agent_version,
                    trace.system_prompt,
                    trace.system_prompt_hash,
                    json.dumps(trace.tool_definitions),
                    trace.full_input,
                    trace.full_output,
                ]
            ],
            column_names=[
                "trace_id",
                "org_id",
                "agent_id",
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
                "session_id",
                "conversation_turn",
                "agent_version",
                "system_prompt",
                "system_prompt_hash",
                "tool_definitions",
                "full_input",
                "full_output",
            ],
        )

        if trace.spans:
            self._insert_spans(trace.trace_id, trace.spans)
        if trace.tool_calls:
            self._insert_tool_calls(trace.trace_id, trace.agent_id, trace.tool_calls)
        if trace.llm_calls:
            self._insert_llm_calls(trace.trace_id, trace.agent_id, trace.llm_calls)

    def _insert_spans(self, trace_id: str, spans: list[SpanCreate]) -> None:
        rows = [
            [
                s.span_id,
                trace_id,
                str(self.org_id),
                s.parent_span_id,
                s.name,
                s.kind,
                s.status,
                s.started_at,
                s.ended_at,
                int((s.ended_at - s.started_at).total_seconds() * 1000),
                json.dumps(s.attributes),
                json.dumps(s.events),
            ]
            for s in spans
        ]
        self.client.insert(
            "spans",
            rows,
            column_names=[
                "span_id",
                "trace_id",
                "org_id",
                "parent_span_id",
                "name",
                "kind",
                "status",
                "started_at",
                "ended_at",
                "duration_ms",
                "attributes",
                "events",
            ],
        )

    def _insert_tool_calls(
        self,
        trace_id: str,
        agent_id: UUID,
        tool_calls: list[ToolCallCreate],
    ) -> None:
        rows = [
            [
                tc.id,
                tc.span_id,
                trace_id,
                str(self.org_id),
                str(agent_id),
                tc.tool_name,
                tc.tool_use_id,
                tc.tool_schema_json,
                tc.turn_index,
                json.dumps(tc.input_data),
                json.dumps(tc.output_data),
                tc.status_code,
                tc.error,
                tc.latency_ms,
                tc.cost_usd,
                tc.started_at,
            ]
            for tc in tool_calls
        ]
        self.client.insert(
            "tool_calls",
            rows,
            column_names=[
                "id",
                "span_id",
                "trace_id",
                "org_id",
                "agent_id",
                "tool_name",
                "tool_use_id",
                "tool_schema_json",
                "turn_index",
                "input_data",
                "output_data",
                "status_code",
                "error",
                "latency_ms",
                "cost_usd",
                "started_at",
            ],
        )

    def _insert_llm_calls(
        self,
        trace_id: str,
        agent_id: UUID,
        llm_calls: list[LLMCallCreate],
    ) -> None:
        rows = [
            [
                lc.id,
                lc.span_id,
                trace_id,
                str(self.org_id),
                str(agent_id),
                lc.provider,
                lc.model,
                lc.prompt_tokens,
                lc.completion_tokens,
                lc.total_tokens,
                lc.cost_usd,
                lc.latency_ms,
                lc.started_at,
                lc.stop_reason,
                lc.temperature or 0,
                lc.thinking_mode,
                lc.cache_read_tokens,
                lc.cache_creation_tokens,
                lc.messages_json,
                lc.response_content_json,
            ]
            for lc in llm_calls
        ]
        self.client.insert(
            "llm_calls",
            rows,
            column_names=[
                "id",
                "span_id",
                "trace_id",
                "org_id",
                "agent_id",
                "provider",
                "model",
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
                "cost_usd",
                "latency_ms",
                "started_at",
                "stop_reason",
                "temperature",
                "thinking_mode",
                "cache_read_tokens",
                "cache_creation_tokens",
                "messages_json",
                "response_content_json",
            ],
        )

    def list_traces(
        self,
        agent_id: UUID | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[dict], str | None]:
        columns = ", ".join(TRACE_LIST_COLUMNS)
        params: dict[str, object] = {"org_id": str(self.org_id), "limit": limit + 1}

        conditions = ["org_id = {org_id:UUID}"]
        if agent_id:
            conditions.append("agent_id = {agent_id:UUID}")
            params["agent_id"] = str(agent_id)
        if cursor:
            conditions.append("started_at < {cursor:DateTime64(6)}")
            params["cursor"] = cursor

        where = " AND ".join(conditions)
        query = (
            f"SELECT {columns} FROM traces"
            f" WHERE {where}"
            " ORDER BY started_at DESC"
            " LIMIT {limit:UInt32}"
        )

        result = self.client.query(query, parameters=params)
        rows = result.result_rows
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]

        items = [_row_to_dict(TRACE_LIST_COLUMNS, r) for r in rows]
        next_cursor = str(rows[-1][4]) if has_more and rows else None
        return items, next_cursor

    def get_trace_detail(self, trace_id: str) -> dict | None:
        params: dict[str, object] = {
            "org_id": str(self.org_id),
            "trace_id": trace_id,
        }
        base_where = "org_id = {org_id:UUID} AND trace_id = {trace_id:String}"

        result = self.client.query(
            f"SELECT * FROM traces WHERE {base_where} LIMIT 1",
            parameters=params,
        )
        if not result.result_rows:
            return None

        trace = _row_to_dict(result.column_names, result.result_rows[0])

        spans = self.client.query(
            f"SELECT * FROM spans WHERE {base_where} ORDER BY started_at",
            parameters=params,
        )
        tool_calls = self.client.query(
            f"SELECT * FROM tool_calls WHERE {base_where} ORDER BY started_at",
            parameters=params,
        )
        llm_calls = self.client.query(
            f"SELECT * FROM llm_calls WHERE {base_where} ORDER BY started_at",
            parameters=params,
        )

        trace["spans"] = [_row_to_dict(spans.column_names, r) for r in spans.result_rows]
        trace["tool_calls"] = [
            _row_to_dict(tool_calls.column_names, r) for r in tool_calls.result_rows
        ]
        trace["llm_calls"] = [
            _row_to_dict(llm_calls.column_names, r) for r in llm_calls.result_rows
        ]
        return trace


def _row_to_dict(columns: list[str] | tuple[str, ...], row: tuple) -> dict:
    return {
        col: (str(val) if not isinstance(val, (str, int, float, bool, type(None))) else val)
        for col, val in zip(columns, row, strict=True)
    }
