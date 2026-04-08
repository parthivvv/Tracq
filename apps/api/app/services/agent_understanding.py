"""Agent Understanding Engine.

Reads traces from ClickHouse and builds a structured understanding of
what an agent does, how it works, what tools it uses, and where it fails.

This understanding feeds the Test Plan Generator, which produces
comprehensive test suites tailored to THIS specific agent.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse

logger = logging.getLogger("tracq.understanding")


@dataclass
class ToolProfile:
    name: str
    call_count: int = 0
    avg_latency_ms: float = 0
    p95_latency_ms: float = 0
    error_rate: float = 0
    common_errors: list[dict[str, Any]] = field(default_factory=list)
    input_fields: list[str] = field(default_factory=list)
    output_fields: list[str] = field(default_factory=list)
    schema: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentUnderstanding:
    """Complete structured understanding of an agent."""

    agent_id: str
    agent_name: str = ""
    trace_count: int = 0

    # From traces
    system_prompt: str = ""
    tool_profiles: list[ToolProfile] = field(default_factory=list)
    tool_definitions: list[dict[str, Any]] = field(default_factory=list)

    # Behavior patterns
    typical_tool_sequences: list[list[str]] = field(default_factory=list)
    avg_turns_per_conversation: float = 0
    avg_cost_per_trace: float = 0
    p95_cost_per_trace: float = 0
    avg_duration_ms: float = 0

    # Failure analysis
    success_rate: float = 0
    failure_modes: list[dict[str, Any]] = field(default_factory=list)

    # Constraints (from manual annotations)
    constraints: list[dict[str, Any]] = field(default_factory=list)

    # Custom events observed
    custom_event_types: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "trace_count": self.trace_count,
            "system_prompt": self.system_prompt[:2000],
            "tool_count": len(self.tool_profiles),
            "tools": [
                {
                    "name": t.name,
                    "call_count": t.call_count,
                    "avg_latency_ms": round(t.avg_latency_ms),
                    "p95_latency_ms": round(t.p95_latency_ms),
                    "error_rate": round(t.error_rate, 3),
                    "common_errors": t.common_errors[:3],
                    "schema": t.schema,
                }
                for t in self.tool_profiles
            ],
            "typical_sequences": self.typical_tool_sequences[:5],
            "avg_cost_per_trace": round(self.avg_cost_per_trace, 4),
            "p95_cost_per_trace": round(self.p95_cost_per_trace, 4),
            "avg_duration_ms": round(self.avg_duration_ms),
            "success_rate": round(self.success_rate, 3),
            "failure_modes": self.failure_modes[:10],
            "constraints": self.constraints,
            "custom_event_types": self.custom_event_types,
        }


def build_agent_understanding(
    org_id: UUID,
    agent_id: UUID,
) -> AgentUnderstanding:
    """Build a complete understanding of an agent from its traces."""
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "agent_id": str(agent_id)}

    understanding = AgentUnderstanding(agent_id=str(agent_id))

    # 1. Basic stats + system prompt
    _load_trace_stats(client, params, understanding)

    # 2. Tool profiles
    _load_tool_profiles(client, params, understanding)

    # 3. Tool sequences (behavior patterns)
    _load_tool_sequences(client, params, understanding)

    # 4. Failure modes
    _load_failure_modes(client, params, understanding)

    # 5. Constraints and custom events from metadata
    _load_metadata_annotations(client, params, understanding)

    # 6. Tool definitions from traces
    _load_tool_definitions(client, params, understanding)

    return understanding


def _load_trace_stats(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    result = client.query(
        """
        SELECT
            count() as cnt,
            any(name) as agent_name,
            anyIf(system_prompt, system_prompt != '') as sys_prompt,
            countIf(status = 'ok') / count() as success_rate,
            avg(total_cost_usd) as avg_cost,
            quantile(0.95)(total_cost_usd) as p95_cost,
            avg(duration_ms) as avg_duration,
            avg(tool_call_count) as avg_tools
        FROM traces
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND started_at > now() - INTERVAL 30 DAY
        """,
        parameters=params,
    )
    if not result.result_rows or result.result_rows[0][0] == 0:
        return

    r = result.result_rows[0]
    understanding.trace_count = int(r[0])
    understanding.agent_name = str(r[1] or "")
    understanding.system_prompt = str(r[2] or "")
    understanding.success_rate = float(r[3])
    understanding.avg_cost_per_trace = float(r[4])
    understanding.p95_cost_per_trace = float(r[5])
    understanding.avg_duration_ms = float(r[6])
    understanding.avg_turns_per_conversation = float(r[7])


def _load_tool_profiles(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    result = client.query(
        """
        SELECT
            tool_name,
            count() as cnt,
            avg(latency_ms) as avg_lat,
            quantile(0.95)(latency_ms) as p95_lat,
            countIf(status_code >= 400) / count() as err_rate
        FROM tool_calls
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND started_at > now() - INTERVAL 30 DAY
        GROUP BY tool_name
        ORDER BY cnt DESC
        """,
        parameters=params,
    )

    for row in result.result_rows:
        profile = ToolProfile(
            name=str(row[0]),
            call_count=int(row[1]),
            avg_latency_ms=float(row[2]),
            p95_latency_ms=float(row[3]),
            error_rate=float(row[4]),
        )

        # Get common errors for this tool
        errors = client.query(
            """
            SELECT status_code, error, count() as cnt
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND tool_name = {tool_name:String}
              AND status_code >= 400
              AND started_at > now() - INTERVAL 30 DAY
            GROUP BY status_code, error
            ORDER BY cnt DESC
            LIMIT 5
            """,
            parameters={**params, "tool_name": profile.name},
        )
        profile.common_errors = [
            {
                "status_code": int(e[0]),
                "error": str(e[1])[:200],
                "count": int(e[2]),
            }
            for e in errors.result_rows
        ]

        understanding.tool_profiles.append(profile)


def _load_tool_sequences(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    """Discover typical tool call sequences from traces."""
    result = client.query(
        """
        SELECT trace_id, groupArray(tool_name) as tools
        FROM (
            SELECT trace_id, tool_name
            FROM tool_calls
            WHERE org_id = {org_id:UUID}
              AND agent_id = {agent_id:UUID}
              AND started_at > now() - INTERVAL 30 DAY
            ORDER BY trace_id, started_at
        )
        GROUP BY trace_id
        LIMIT 100
        """,
        parameters=params,
    )

    sequence_counts: dict[str, int] = {}
    for row in result.result_rows:
        tools = row[1] if isinstance(row[1], list) else []
        key = " → ".join(str(t) for t in tools)
        sequence_counts[key] = sequence_counts.get(key, 0) + 1

    top_sequences = sorted(
        sequence_counts.items(),
        key=lambda x: x[1],
        reverse=True,
    )[:5]

    understanding.typical_tool_sequences = [seq.split(" → ") for seq, _count in top_sequences]


def _load_failure_modes(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    result = client.query(
        """
        SELECT
            tool_name,
            status_code,
            error,
            count() as cnt
        FROM tool_calls
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND (status_code >= 400 OR error != '')
          AND started_at > now() - INTERVAL 30 DAY
        GROUP BY tool_name, status_code, error
        ORDER BY cnt DESC
        LIMIT 20
        """,
        parameters=params,
    )

    understanding.failure_modes = [
        {
            "tool": str(r[0]),
            "status_code": int(r[1]),
            "error": str(r[2])[:200],
            "count": int(r[3]),
        }
        for r in result.result_rows
    ]


def _load_metadata_annotations(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    """Extract custom events and constraints from trace metadata."""
    result = client.query(
        """
        SELECT metadata
        FROM traces
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND metadata != '{}'
          AND started_at > now() - INTERVAL 30 DAY
        LIMIT 50
        """,
        parameters=params,
    )

    event_types: set[str] = set()
    constraints: dict[str, dict] = {}

    for row in result.result_rows:
        raw = row[0]
        try:
            meta = json.loads(raw) if isinstance(raw, str) else raw
        except (json.JSONDecodeError, TypeError):
            continue

        if not isinstance(meta, dict):
            continue

        for event in meta.get("events", []):
            if isinstance(event, dict) and "name" in event:
                event_types.add(event["name"])

        for constraint in meta.get("constraints", []):
            if isinstance(constraint, dict) and "name" in constraint:
                constraints[constraint["name"]] = constraint

    understanding.custom_event_types = sorted(event_types)
    understanding.constraints = list(constraints.values())


def _load_tool_definitions(
    client: Client,
    params: dict,
    understanding: AgentUnderstanding,
) -> None:
    """Load tool definitions from traces (stored as JSON array)."""
    result = client.query(
        """
        SELECT tool_definitions
        FROM traces
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND tool_definitions != '[]'
          AND tool_definitions != ''
          AND started_at > now() - INTERVAL 30 DAY
        ORDER BY started_at DESC
        LIMIT 1
        """,
        parameters=params,
    )

    if result.result_rows:
        raw = result.result_rows[0][0]
        try:
            defs = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(defs, list):
                understanding.tool_definitions = defs
                for tool_def in defs:
                    name = tool_def.get("name", "")
                    for profile in understanding.tool_profiles:
                        if profile.name == name:
                            profile.schema = tool_def.get(
                                "input_schema",
                                {},
                            )
        except (json.JSONDecodeError, TypeError):
            pass
