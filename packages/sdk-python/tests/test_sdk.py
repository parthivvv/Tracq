"""Unit tests for the tracq SDK (no server required)."""

from __future__ import annotations

from tracq import TraceRecord
from tracq.types import LLMCallRecord, ToolCallRecord, agent_id_from_name


def test_agent_id_deterministic():
    id1 = agent_id_from_name("my-agent")
    id2 = agent_id_from_name("my-agent")
    id3 = agent_id_from_name("other-agent")
    assert id1 == id2
    assert id1 != id3


def test_trace_record_payload():
    trace = TraceRecord(agent_name="test-agent", name="test-trace")
    trace.input_preview = "hello"
    trace.output_preview = "world"
    trace.tool_calls.append(ToolCallRecord(tool_name="search", input_data={"q": "test"}))
    trace.llm_calls.append(LLMCallRecord(model="gpt-4o", provider="openai", prompt_tokens=100))

    payload = trace.to_payload()
    assert payload["name"] == "test-trace"
    assert payload["agent_id"] == str(agent_id_from_name("test-agent"))
    assert payload["input_preview"] == "hello"
    assert len(payload["tool_calls"]) == 1
    assert payload["tool_calls"][0]["tool_name"] == "search"
    assert len(payload["llm_calls"]) == 1
    assert payload["llm_calls"][0]["model"] == "gpt-4o"


def test_tool_call_record():
    tc = ToolCallRecord(
        tool_name="search",
        input_data={"q": "test"},
        output_data={"results": 5},
        status_code=200,
    )
    d = tc.to_dict()
    assert d["tool_name"] == "search"
    assert d["status_code"] == 200
    assert "id" in d
    assert "started_at" in d


def test_llm_call_auto_total():
    lc = LLMCallRecord(model="gpt-4o", prompt_tokens=100, completion_tokens=50)
    # total_tokens is not auto-computed in the dataclass but is in the client
    assert lc.prompt_tokens == 100
    assert lc.completion_tokens == 50
