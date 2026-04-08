"""Tests for the sync LogRun client."""

from __future__ import annotations

from tracq import LogRun
from tracq.types import TraceRecord


def test_sync_client_creates():
    """LogRun initializes without error."""
    lr = LogRun(api_key="tr_test_key", base_url="http://localhost:9999")
    assert lr._api_key == "tr_test_key"
    lr.close()


def test_sync_client_context_manager():
    """LogRun works as a context manager."""
    with LogRun(api_key="tr_test", base_url="http://localhost:9999") as lr:
        assert lr._api_key == "tr_test"


def test_tool_call_outside_trace_warns(caplog):
    """Tool call outside trace context logs warning."""
    import logging

    with caplog.at_level(logging.WARNING, logger="tracq"):
        lr = LogRun(api_key="tr_test", base_url="http://localhost:9999")
        lr.tool_call("search", input={"q": "test"})
    assert "outside" in caplog.text.lower() or len(caplog.records) > 0


def test_llm_call_outside_trace_warns(caplog):
    """LLM call outside trace context logs warning."""
    import logging

    with caplog.at_level(logging.WARNING, logger="tracq"):
        lr = LogRun(api_key="tr_test", base_url="http://localhost:9999")
        lr.llm_call("gpt-4o", prompt_tokens=100, completion_tokens=50)
    assert "outside" in caplog.text.lower() or len(caplog.records) > 0


def test_llm_call_auto_total_tokens():
    """LLM call auto-computes total_tokens when 0."""
    lr = LogRun(api_key="tr_test", base_url="http://localhost:9999")
    lr._current_trace = TraceRecord(agent_name="test")
    record = lr.llm_call("gpt-4o", prompt_tokens=100, completion_tokens=50)
    assert record.total_tokens == 150


def test_tool_call_in_trace():
    """Tool calls within trace get appended correctly."""
    lr = LogRun(api_key="tr_test", base_url="http://localhost:9999")
    lr._current_trace = TraceRecord(agent_name="test")
    lr.tool_call("search", input={"q": "test"}, output={"results": 5}, status_code=200)
    lr.tool_call("fetch", input={"url": "http://..."}, status_code=404, error="Not found")
    assert len(lr._current_trace.tool_calls) == 2
    assert lr._current_trace.tool_calls[0].tool_name == "search"
    assert lr._current_trace.tool_calls[1].status_code == 404
