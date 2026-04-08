"""Agent World Model — Graphiti + FalkorDB temporal knowledge graph.

Builds a living knowledge graph from production traces. Tracks tool behaviors,
failure patterns, agent decisions, and causal relationships with bi-temporal
validity. This is log.run's brain — it grows with every trace.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from graphiti_core import Graphiti
from graphiti_core.driver.falkordb_driver import FalkorDriver
from graphiti_core.llm_client import LLMConfig
from graphiti_core.llm_client.anthropic_client import AnthropicClient

logger = logging.getLogger(__name__)

_graphiti: Graphiti | None = None


async def get_graphiti() -> Graphiti:
    """Get or initialize the Graphiti client connected to FalkorDB."""
    global _graphiti
    if _graphiti is not None:
        return _graphiti

    falkordb_host = os.environ.get("FALKORDB_HOST", "localhost")
    falkordb_port = int(os.environ.get("FALKORDB_PORT", "6380"))
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")

    driver = FalkorDriver(
        host=falkordb_host,
        port=falkordb_port,
    )

    llm_client = AnthropicClient(
        config=LLMConfig(
            api_key=anthropic_key,
            model="claude-sonnet-4-20250514",
        ),
    )

    _graphiti = Graphiti(
        graph_driver=driver,
        llm_client=llm_client,
    )

    await _graphiti.build_indices_and_constraints()
    logger.info("World Model initialized (FalkorDB %s:%s)", falkordb_host, falkordb_port)
    return _graphiti


async def ingest_trace_to_world_model(
    org_id: UUID,
    agent_id: UUID,
    trace_data: dict[str, Any],
) -> None:
    """Feed a trace into the World Model as a Graphiti episode.

    Graphiti auto-extracts:
    - Tool entities (names, schemas, behaviors)
    - Failure patterns (error types, frequencies, conditions)
    - Agent decision patterns (tool sequences, routing)
    - Temporal relationships (when behaviors changed)
    """
    graphiti = await get_graphiti()
    episode_text = _build_episode_text(org_id, agent_id, trace_data)
    group_id = f"org_{str(org_id).replace('-', '')}_agent_{str(agent_id).replace('-', '')}"

    try:
        await graphiti.add_episode(
            name=f"trace:{trace_data.get('trace_id', 'unknown')}",
            episode_body=episode_text,
            source_description=f"Production trace from agent {agent_id}",
            group_id=group_id,
            reference_time=datetime.now(UTC),
        )
        logger.debug("Trace %s ingested into World Model", trace_data.get("trace_id"))
    except Exception:
        logger.exception("Failed to ingest trace into World Model")


async def query_tool_knowledge(
    org_id: UUID,
    agent_id: UUID,
    tool_name: str,
) -> list[dict[str, Any]]:
    """Query the World Model for knowledge about a specific tool."""
    graphiti = await get_graphiti()
    group_id = f"org_{str(org_id).replace('-', '')}_agent_{str(agent_id).replace('-', '')}"

    results = await graphiti.search(
        query=f"tool {tool_name} behavior failures latency errors",
        group_ids=[group_id],
        num_results=20,
    )

    return [
        {
            "fact": edge.fact,
            "source": edge.name,
            "valid_from": str(edge.valid_at) if edge.valid_at else None,
            "invalid_from": str(edge.invalid_at) if edge.invalid_at else None,
        }
        for edge in results
    ]


async def query_failure_patterns(
    org_id: UUID,
    agent_id: UUID,
) -> list[dict[str, Any]]:
    """Query the World Model for failure patterns across all tools."""
    graphiti = await get_graphiti()
    group_id = f"org_{str(org_id).replace('-', '')}_agent_{str(agent_id).replace('-', '')}"

    results = await graphiti.search(
        query="failures errors timeouts rate limits tool failures exceptions",
        group_ids=[group_id],
        num_results=30,
    )

    return [
        {
            "fact": edge.fact,
            "source": edge.name,
            "valid_from": str(edge.valid_at) if edge.valid_at else None,
        }
        for edge in results
    ]


async def query_agent_behavior(
    org_id: UUID,
    agent_id: UUID,
    query: str,
) -> list[dict[str, Any]]:
    """General-purpose query against the World Model."""
    graphiti = await get_graphiti()
    group_id = f"org_{str(org_id).replace('-', '')}_agent_{str(agent_id).replace('-', '')}"

    results = await graphiti.search(
        query=query,
        group_ids=[group_id],
        num_results=20,
    )

    return [
        {
            "fact": edge.fact,
            "source": edge.name,
            "valid_from": str(edge.valid_at) if edge.valid_at else None,
        }
        for edge in results
    ]


async def classify_facts_to_fault_specs(
    facts: list[dict[str, Any]],
    trajectory: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Map World Model facts to fault specs per tool name using LLM classification.

    Takes raw Graphiti facts like "lookup_order returned 429 rate limit errors"
    and classifies them into structured fault types with parameters.

    Returns: { tool_name: [ {fault_type, parameters, reason} ] }
    """
    import anthropic

    tool_names = {entry.get("tool_name", "") for entry in trajectory if entry.get("tool_name")}
    if not tool_names or not facts:
        return {}

    # Group facts by which tool they mention
    tool_facts: dict[str, list[str]] = {name: [] for name in tool_names}
    unmatched: list[str] = []

    for fact_entry in facts:
        fact_text = fact_entry.get("fact", "")
        matched = False
        for name in tool_names:
            if name in fact_text.lower() or name.replace("_", " ") in fact_text.lower():
                tool_facts[name].append(fact_text)
                matched = True
                break
        if not matched:
            unmatched.append(fact_text)

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        return _default_fault_specs(tool_names)

    client = anthropic.Anthropic(api_key=api_key)
    result: dict[str, list[dict[str, Any]]] = {}

    for tool_name in tool_names:
        facts_for_tool = tool_facts.get(tool_name, [])
        if not facts_for_tool:
            # No production data for this tool — minimal defaults
            result[tool_name] = [
                {"fault_type": "timeout", "parameters": {}, "reason": "default"},
                {"fault_type": "server_error", "parameters": {}, "reason": "default"},
            ]
            continue

        facts_text = "\n".join(f"- {f}" for f in facts_for_tool)

        try:
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                temperature=0,
                system=[
                    {
                        "type": "text",
                        "text": (
                            "You classify production failure facts into test fault types. "
                            "Return ONLY a JSON array of fault specs."
                        ),
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": _build_classification_prompt(tool_name, facts_text),
                    }
                ],
            )

            raw = response.content[0].text.strip()
            # Parse JSON from response (handle markdown code blocks)
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                result[tool_name] = parsed
            else:
                result[tool_name] = []
        except Exception:
            logger.warning("LLM classification failed for tool %s, using defaults", tool_name)
            result[tool_name] = [
                {"fault_type": "timeout", "parameters": {}, "reason": "classification failed"},
            ]

    return result


def _default_fault_specs(tool_names: set[str]) -> dict[str, list[dict[str, Any]]]:
    """Minimal default fault specs when World Model has no data."""
    return {
        name: [
            {"fault_type": "timeout", "parameters": {}, "reason": "default"},
            {"fault_type": "server_error", "parameters": {}, "reason": "default"},
        ]
        for name in tool_names
    }


def _build_classification_prompt(tool_name: str, facts_text: str) -> str:
    fault_types = (
        "timeout, rate_limit, wrong_data, missing_fields, "
        "stale_data, schema_drift, empty_response, "
        "type_mismatch, partial_failure, "
        "permission_denied, server_error, slow_response"
    )
    return (
        "You are classifying production failure facts "
        "into test fault types.\n\n"
        f"Available fault types: {fault_types}\n\n"
        f"Facts about tool '{tool_name}':\n{facts_text}\n\n"
        "Return ONLY a JSON array of fault specs:\n"
        '[{"fault_type":"...","parameters":{...},"reason":"..."}]\n\n'
        "Rules:\n"
        "- Only fault types evidenced by the facts\n"
        "- For rate_limit, include retry_after_s if mentioned\n"
        "- For timeout/slow, include delay_ms from latencies\n"
        "- For specific error codes, include in parameters\n"
        "- If no relevant facts, return []\n"
        "- Return ONLY the JSON array, no other text"
    )


def _build_episode_text(
    org_id: UUID,
    agent_id: UUID,
    trace: dict[str, Any],
) -> str:
    """Convert a trace into structured text for Graphiti knowledge extraction."""
    parts = []
    trace_id = trace.get("trace_id", "unknown")
    status = trace.get("status", "unknown")
    name = trace.get("name", "")

    parts.append(
        f"Agent trace '{name}' (ID: {trace_id}) for agent {agent_id} "
        f"completed with status: {status}."
    )

    system_prompt = trace.get("system_prompt", "")
    if system_prompt:
        parts.append(f"The agent's system prompt: {system_prompt[:300]}")

    tool_calls = trace.get("tool_calls", [])
    if tool_calls:
        parts.append(f"The agent made {len(tool_calls)} tool calls:")
        for tc in tool_calls:
            tc_name = tc.get("tool_name", "unknown")
            tc_status = tc.get("status_code", 200)
            tc_latency = tc.get("latency_ms", 0)
            tc_error = tc.get("error", "")
            tc_input = json.dumps(tc.get("input_data", {}))[:200]
            tc_output = json.dumps(tc.get("output_data", {}))[:200]

            line = f"  - Tool '{tc_name}': status={tc_status}, latency={tc_latency}ms"
            if tc_status >= 400:
                line += f", ERROR: {tc_error or 'HTTP ' + str(tc_status)}"
            line += f". Input: {tc_input}. Output: {tc_output}"
            parts.append(line)

    llm_calls = trace.get("llm_calls", [])
    if llm_calls:
        parts.append(f"The agent made {len(llm_calls)} LLM calls:")
        for lc in llm_calls:
            model = lc.get("model", "unknown")
            tokens = lc.get("total_tokens", 0)
            cost = lc.get("cost_usd", 0)
            stop = lc.get("stop_reason", "")
            parts.append(f"  - Model '{model}': {tokens} tokens, ${cost:.4f}, stop_reason={stop}")

    total_cost = sum(lc.get("cost_usd", 0) for lc in llm_calls)
    total_cost += sum(tc.get("cost_usd", 0) for tc in tool_calls)
    duration = trace.get("duration_ms", 0)
    if duration or total_cost:
        parts.append(f"Total execution: {duration}ms, ${total_cost:.4f}.")

    failed_tools = [tc for tc in tool_calls if tc.get("status_code", 200) >= 400]
    if failed_tools:
        names = ", ".join(
            f"'{tc['tool_name']}' ({tc.get('status_code', '?')})" for tc in failed_tools
        )
        parts.append(f"FAILURE: {len(failed_tools)} tool(s) returned errors: {names}")

    full_input = trace.get("full_input", trace.get("input_preview", ""))
    full_output = trace.get("full_output", trace.get("output_preview", ""))
    if full_input:
        parts.append(f"User input: {full_input[:300]}")
    if full_output:
        parts.append(f"Agent output: {full_output[:300]}")

    version = trace.get("agent_version", "")
    if version:
        parts.append(f"Agent version: {version}")

    return "\n".join(parts)
