"""Tests for AsyncLogRun client."""

from __future__ import annotations

from tracq import AsyncLogRun
from tracq.types import agent_id_from_name


def test_capture_input_from_args():
    """Decorator captures first positional arg."""
    from tracq.async_client import _capture_input

    assert _capture_input(("hello",), {}) == "hello"


def test_capture_input_from_kwargs():
    """Decorator captures kwargs."""
    from tracq.async_client import _capture_input

    result = _capture_input((), {"message": "hi", "user_id": 123})
    assert "message" in result
    assert "hi" in result
    assert "user_id" in result


def test_capture_input_both():
    """Captures both args and kwargs."""
    from tracq.async_client import _capture_input

    result = _capture_input(("query",), {"limit": 10})
    assert "query" in result
    assert "limit" in result


def test_async_client_creates():
    """AsyncLogRun initializes without error."""
    lr = AsyncLogRun(api_key="tr_test_key", base_url="http://localhost:9999")
    assert lr._api_key == "tr_test_key"


def test_tool_call_records_latency():
    """Tool call records non-zero latency when latency_ms is provided."""
    lr = AsyncLogRun(api_key="tr_test")
    # Simulate being in a trace context
    from tracq.types import TraceRecord

    lr._current_trace = TraceRecord(agent_name="test")
    record = lr.tool_call("search", input={"q": "test"}, latency_ms=150)
    assert record.latency_ms == 150


def test_llm_call_auto_total_tokens():
    """LLM call auto-computes total_tokens."""
    lr = AsyncLogRun(api_key="tr_test")
    from tracq.types import TraceRecord

    lr._current_trace = TraceRecord(agent_name="test")
    record = lr.llm_call("gpt-4o", prompt_tokens=100, completion_tokens=50)
    assert record.total_tokens == 150


def test_agent_id_deterministic():
    """Same agent name produces same ID."""
    id1 = agent_id_from_name("my-agent")
    id2 = agent_id_from_name("my-agent")
    assert id1 == id2
