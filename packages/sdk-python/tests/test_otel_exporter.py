"""Tests for the OTel span exporter (TracqSpanExporter).

Tests the conversion logic from OTel spans to Tracq trace format
without requiring a running server.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from tracq.otel_exporter import (
    TracqSpanExporter,
    _extract_system_prompt,
    _ns_to_iso,
    _safe_json_dict,
    _safe_json_list,
    _span_duration_ms,
)


def test_ns_to_iso_converts():
    """Nanosecond timestamp converts to ISO string."""
    # 1_000_000_000 ns = 1 second after epoch
    result = _ns_to_iso(1_000_000_000)
    assert "1970-01-01" in result


def test_ns_to_iso_handles_none():
    """None timestamp returns empty string."""
    assert _ns_to_iso(None) == ""
    assert _ns_to_iso(0) == ""


def test_safe_json_dict_from_string():
    """Parses JSON string to dict."""
    result = _safe_json_dict('{"key": "value"}')
    assert result == {"key": "value"}


def test_safe_json_dict_from_dict():
    """Passes through dict directly."""
    result = _safe_json_dict({"key": "value"})
    assert result == {"key": "value"}


def test_safe_json_dict_invalid():
    """Invalid JSON returns raw wrapper."""
    result = _safe_json_dict("not json")
    assert result == {"raw": "not json"}


def test_safe_json_list_from_string():
    """Parses JSON string to list."""
    result = _safe_json_list('[{"name": "tool1"}]')
    assert len(result) == 1
    assert result[0]["name"] == "tool1"


def test_safe_json_list_from_list():
    """Passes through list directly."""
    result = _safe_json_list([1, 2, 3])
    assert result == [1, 2, 3]


def test_safe_json_list_invalid():
    """Invalid JSON returns empty list."""
    result = _safe_json_list("not json")
    assert result == []


def test_extract_system_prompt_plain():
    """Extracts plain string prompt."""
    result = _extract_system_prompt({"gen_ai.system_instructions": "You are helpful"})
    assert result == "You are helpful"


def test_extract_system_prompt_json_list():
    """Extracts prompt from JSON list format."""
    import json

    prompt_list = json.dumps([{"content": "You are a support agent"}])
    result = _extract_system_prompt({"gen_ai.system_instructions": prompt_list})
    assert result == "You are a support agent"


def test_extract_system_prompt_empty():
    """Returns empty for missing prompt."""
    result = _extract_system_prompt({})
    assert result == ""


def test_span_duration_ms():
    """Calculates duration from span start/end times."""
    span = MagicMock()
    span.start_time = 1_000_000_000  # 1 second in ns
    span.end_time = 1_500_000_000  # 1.5 seconds in ns
    assert _span_duration_ms(span) == 500


def test_span_duration_ms_no_times():
    """Returns 0 when times are missing."""
    span = MagicMock()
    span.start_time = None
    span.end_time = None
    assert _span_duration_ms(span) == 0


def test_exporter_creates():
    """TracqSpanExporter initializes without error."""
    exporter = TracqSpanExporter(api_key="tr_test", base_url="http://localhost:9999")
    assert exporter._api_key == "tr_test"
    exporter.shutdown()


def test_exporter_empty_spans():
    """Empty span list returns SUCCESS."""
    from opentelemetry.sdk.trace.export import SpanExportResult

    exporter = TracqSpanExporter(api_key="tr_test", base_url="http://localhost:9999")
    result = exporter.export([])
    assert result == SpanExportResult.SUCCESS
    exporter.shutdown()


def test_exporter_force_flush():
    """force_flush returns True."""
    exporter = TracqSpanExporter(api_key="tr_test", base_url="http://localhost:9999")
    assert exporter.force_flush() is True
    exporter.shutdown()
