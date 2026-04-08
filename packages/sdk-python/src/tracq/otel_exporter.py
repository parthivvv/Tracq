"""OTel SpanExporter that sends GenAI spans to Tracq.

Converts OpenTelemetry semantic convention spans (gen_ai.* and openinference.*)
into Tracq trace format. Works with any framework that emits OTel spans.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from typing import Any

import httpx
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

logger = logging.getLogger("tracq.otel")

# OTel GenAI semantic convention attribute names
_GENAI_OPERATION = "gen_ai.operation.name"
_GENAI_MODEL = "gen_ai.request.model"
_GENAI_PROVIDER = "gen_ai.provider.name"
_GENAI_INPUT_TOKENS = "gen_ai.usage.input_tokens"
_GENAI_OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
_GENAI_FINISH_REASONS = "gen_ai.response.finish_reasons"
_GENAI_CONVERSATION_ID = "gen_ai.conversation.id"
_GENAI_SYSTEM_INSTRUCTIONS = "gen_ai.system_instructions"
_GENAI_TOOL_DEFINITIONS = "gen_ai.tool.definitions"
_GENAI_INPUT_MESSAGES = "gen_ai.input.messages"
_GENAI_OUTPUT_MESSAGES = "gen_ai.output.messages"
_GENAI_TOOL_NAME = "gen_ai.tool.name"
_GENAI_TOOL_CALL_ID = "gen_ai.tool.call.id"
_GENAI_TOOL_CALL_ARGS = "gen_ai.tool.call.arguments"
_GENAI_TOOL_CALL_RESULT = "gen_ai.tool.call.result"
_GENAI_TEMPERATURE = "gen_ai.request.temperature"

# OpenInference fallback attributes
_OI_INPUT = "input.value"
_OI_OUTPUT = "output.value"
_OI_LLM_INPUT = "llm.input_messages"
_OI_LLM_OUTPUT = "llm.output_messages"
_OI_TOOL_NAME = "tool.name"
_OI_TOOL_PARAMS = "tool.parameters"
_OI_TOOL_OUTPUT = "tool.output"


class TracqSpanExporter(SpanExporter):
    """Exports OTel spans to Tracq as traces."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key or os.environ.get("TRACQ_API_KEY", "")
        self._base_url = (
            base_url or os.environ.get("TRACQ_BASE_URL", "http://localhost:8000")
        ).rstrip("/")
        self._client = httpx.Client(
            base_url=f"{self._base_url}/api/v1",
            headers={"X-Api-Key": self._api_key},
            timeout=10.0,
        )

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        """Convert OTel spans to Tracq traces and send them."""
        if not spans:
            return SpanExportResult.SUCCESS

        traces = self._group_spans_into_traces(spans)

        for trace_payload in traces:
            try:
                response = self._client.post("/traces/", json=trace_payload)
                response.raise_for_status()
            except Exception:
                logger.warning(
                    "Failed to export trace %s",
                    trace_payload.get("trace_id", "?"),
                    exc_info=True,
                )
                return SpanExportResult.FAILURE

        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        self._client.close()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True

    def _group_spans_into_traces(
        self,
        spans: Sequence[ReadableSpan],
    ) -> list[dict[str, Any]]:
        """Group spans by trace_id and convert to Tracq trace format."""
        by_trace: dict[str, list[ReadableSpan]] = {}
        for span in spans:
            ctx = span.context
            if ctx:
                tid = format(ctx.trace_id, "032x")
                by_trace.setdefault(tid, []).append(span)

        results = []
        for trace_id, trace_spans in by_trace.items():
            trace = self._build_trace(trace_id, trace_spans)
            if trace:
                results.append(trace)
        return results

    def _build_trace(
        self,
        trace_id: str,
        spans: list[ReadableSpan],
    ) -> dict[str, Any] | None:
        """Convert a group of OTel spans into a single Tracq trace."""
        if not spans:
            return None

        spans.sort(key=lambda s: s.start_time or 0)
        root = spans[0]
        attrs = dict(root.attributes or {})

        agent_name = attrs.get("agent.name", root.name or "otel-agent")

        # Determine agent_id from agent name
        from tracq.types import agent_id_from_name

        trace_payload: dict[str, Any] = {
            "trace_id": f"otel_{trace_id[:16]}",
            "agent_id": str(agent_id_from_name(str(agent_name))),
            "name": root.name or "",
            "status": "error" if root.status and root.status.is_ok is False else "ok",
            "started_at": _ns_to_iso(root.start_time),
            "ended_at": _ns_to_iso(root.end_time),
            "session_id": str(attrs.get(_GENAI_CONVERSATION_ID, "")),
            "system_prompt": _extract_system_prompt(attrs),
            "tool_definitions": _safe_json_list(
                attrs.get(_GENAI_TOOL_DEFINITIONS, "[]"),
            ),
            "full_input": str(attrs.get(_OI_INPUT, "")),
            "full_output": str(attrs.get(_OI_OUTPUT, "")),
            "input_preview": str(attrs.get(_OI_INPUT, ""))[:500],
            "output_preview": str(attrs.get(_OI_OUTPUT, ""))[:500],
            "metadata": {"otel_trace_id": trace_id},
            "tool_calls": [],
            "llm_calls": [],
        }

        for span in spans:
            s_attrs = dict(span.attributes or {})
            s_op = s_attrs.get(_GENAI_OPERATION, "")

            if s_op == "execute_tool" or s_attrs.get(_OI_TOOL_NAME):
                trace_payload["tool_calls"].append(
                    self._span_to_tool_call(span, s_attrs),
                )
            elif s_op in ("chat", "text_completion", "generate_content") or s_attrs.get(
                _GENAI_MODEL
            ):
                trace_payload["llm_calls"].append(
                    self._span_to_llm_call(span, s_attrs),
                )

        return trace_payload

    def _span_to_tool_call(
        self,
        span: ReadableSpan,
        attrs: dict,
    ) -> dict[str, Any]:
        sid = format(span.context.span_id, "016x") if span.context else ""
        return {
            "id": sid,
            "tool_name": str(
                attrs.get(_GENAI_TOOL_NAME, attrs.get(_OI_TOOL_NAME, span.name or ""))
            ),
            "tool_use_id": str(attrs.get(_GENAI_TOOL_CALL_ID, "")),
            "input_data": _safe_json_dict(
                attrs.get(_GENAI_TOOL_CALL_ARGS, attrs.get(_OI_TOOL_PARAMS, "{}")),
            ),
            "output_data": _safe_json_dict(
                attrs.get(_GENAI_TOOL_CALL_RESULT, attrs.get(_OI_TOOL_OUTPUT, "{}")),
            ),
            "status_code": 500 if (span.status and not span.status.is_ok) else 200,
            "error": str(span.status.description or "") if span.status else "",
            "latency_ms": _span_duration_ms(span),
            "started_at": _ns_to_iso(span.start_time),
        }

    def _span_to_llm_call(
        self,
        span: ReadableSpan,
        attrs: dict,
    ) -> dict[str, Any]:
        sid = format(span.context.span_id, "016x") if span.context else ""
        input_tokens = int(attrs.get(_GENAI_INPUT_TOKENS, 0))
        output_tokens = int(attrs.get(_GENAI_OUTPUT_TOKENS, 0))
        finish_reasons = attrs.get(_GENAI_FINISH_REASONS, [])
        stop_reason = finish_reasons[0] if finish_reasons else ""

        return {
            "id": sid,
            "provider": str(attrs.get(_GENAI_PROVIDER, "")),
            "model": str(attrs.get(_GENAI_MODEL, "")),
            "prompt_tokens": input_tokens,
            "completion_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "cost_usd": 0.0,
            "latency_ms": _span_duration_ms(span),
            "started_at": _ns_to_iso(span.start_time),
            "stop_reason": str(stop_reason),
            "temperature": float(attrs.get(_GENAI_TEMPERATURE, 0)),
            "messages_json": str(attrs.get(_GENAI_INPUT_MESSAGES, attrs.get(_OI_LLM_INPUT, ""))),
            "response_content_json": str(
                attrs.get(_GENAI_OUTPUT_MESSAGES, attrs.get(_OI_LLM_OUTPUT, ""))
            ),
        }


def _ns_to_iso(ns: int | None) -> str:
    """Convert nanosecond timestamp to ISO string."""
    if not ns:
        return ""
    from datetime import datetime, timezone

    try:
        from datetime import UTC
    except ImportError:  # Python < 3.11
        UTC = timezone.utc

    return datetime.fromtimestamp(ns / 1e9, tz=UTC).isoformat()


def _span_duration_ms(span: ReadableSpan) -> int:
    if span.start_time and span.end_time:
        return int((span.end_time - span.start_time) / 1e6)
    return 0


def _extract_system_prompt(attrs: dict) -> str:
    raw = attrs.get(_GENAI_SYSTEM_INSTRUCTIONS, "")
    if not raw:
        return ""
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list) and parsed:
                return str(parsed[0].get("content", parsed[0]))
        except (json.JSONDecodeError, TypeError):
            return raw
    return str(raw)


def _safe_json_dict(val: Any) -> dict:
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, dict) else {"raw": val}
        except (json.JSONDecodeError, TypeError):
            return {"raw": val}
    return {}


def _safe_json_list(val: Any) -> list:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []
    return []
