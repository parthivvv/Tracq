from __future__ import annotations

from urllib.parse import urlparse

import clickhouse_connect
from clickhouse_connect.driver.client import Client

from app.config import get_settings

_client: Client | None = None

_TABLES: dict[str, str] = {
    "traces": """
        CREATE TABLE IF NOT EXISTS traces (
            trace_id String,
            org_id UUID,
            agent_id UUID,
            name String DEFAULT '',
            status Enum8('ok' = 0, 'error' = 1, 'timeout' = 2),
            started_at DateTime64(6, 'UTC'),
            ended_at DateTime64(6, 'UTC'),
            duration_ms UInt64,
            total_cost_usd Float64 DEFAULT 0,
            total_tokens UInt64 DEFAULT 0,
            tool_call_count UInt16 DEFAULT 0,
            llm_call_count UInt16 DEFAULT 0,
            input_preview String DEFAULT '',
            output_preview String DEFAULT '',
            metadata String DEFAULT '{}',
            session_id String DEFAULT '',
            conversation_turn UInt16 DEFAULT 0,
            agent_version String DEFAULT '',
            system_prompt String DEFAULT '',
            system_prompt_hash String DEFAULT '',
            tool_definitions String DEFAULT '[]',
            full_input String DEFAULT '',
            full_output String DEFAULT '',
            created_at DateTime64(6, 'UTC') DEFAULT now64(6)
        )
        ENGINE = ReplacingMergeTree(created_at)
        PARTITION BY toYYYYMM(started_at)
        ORDER BY (org_id, agent_id, started_at, trace_id)
        TTL toDateTime(started_at) + INTERVAL 90 DAY
    """,
    "spans": """
        CREATE TABLE IF NOT EXISTS spans (
            span_id String,
            trace_id String,
            org_id UUID,
            parent_span_id String DEFAULT '',
            name String,
            kind Enum8('internal'=0, 'tool_call'=1, 'llm_call'=2, 'memory'=3, 'routing'=4),
            status Enum8('ok' = 0, 'error' = 1),
            started_at DateTime64(6, 'UTC'),
            ended_at DateTime64(6, 'UTC'),
            duration_ms UInt64,
            attributes String DEFAULT '{}',
            events String DEFAULT '[]',
            created_at DateTime64(6, 'UTC') DEFAULT now64(6)
        )
        ENGINE = ReplacingMergeTree(created_at)
        PARTITION BY toYYYYMM(started_at)
        ORDER BY (org_id, trace_id, started_at, span_id)
        TTL toDateTime(started_at) + INTERVAL 90 DAY
    """,
    "tool_calls": """
        CREATE TABLE IF NOT EXISTS tool_calls (
            id String,
            span_id String,
            trace_id String,
            org_id UUID,
            agent_id UUID,
            tool_name String,
            tool_use_id String DEFAULT '',
            tool_schema_json String DEFAULT '',
            turn_index UInt16 DEFAULT 0,
            input_data String DEFAULT '{}',
            output_data String DEFAULT '{}',
            status_code UInt16 DEFAULT 200,
            error String DEFAULT '',
            latency_ms UInt64,
            cost_usd Float64 DEFAULT 0,
            started_at DateTime64(6, 'UTC'),
            created_at DateTime64(6, 'UTC') DEFAULT now64(6)
        )
        ENGINE = ReplacingMergeTree(created_at)
        PARTITION BY toYYYYMM(started_at)
        ORDER BY (org_id, tool_name, started_at, id)
        TTL toDateTime(started_at) + INTERVAL 90 DAY
    """,
    "llm_calls": """
        CREATE TABLE IF NOT EXISTS llm_calls (
            id String,
            span_id String,
            trace_id String,
            org_id UUID,
            agent_id UUID,
            provider String,
            model String,
            prompt_tokens UInt32,
            completion_tokens UInt32,
            total_tokens UInt32,
            cost_usd Float64 DEFAULT 0,
            latency_ms UInt64,
            started_at DateTime64(6, 'UTC'),
            stop_reason String DEFAULT '',
            temperature Float32 DEFAULT 0,
            thinking_mode String DEFAULT '',
            cache_read_tokens UInt32 DEFAULT 0,
            cache_creation_tokens UInt32 DEFAULT 0,
            messages_json String DEFAULT '',
            response_content_json String DEFAULT '',
            created_at DateTime64(6, 'UTC') DEFAULT now64(6)
        )
        ENGINE = ReplacingMergeTree(created_at)
        PARTITION BY toYYYYMM(started_at)
        ORDER BY (org_id, model, started_at, id)
        TTL toDateTime(started_at) + INTERVAL 90 DAY
    """,
}


def get_clickhouse() -> Client:
    global _client
    if _client is not None:
        return _client

    settings = get_settings()
    parsed = urlparse(settings.clickhouse_url)

    _client = clickhouse_connect.get_client(
        host=parsed.hostname or "localhost",
        port=parsed.port or 8123,
        username=parsed.username or "default",
        password=parsed.password or "",
        database=parsed.path.lstrip("/") or "default",
    )
    return _client


def init_clickhouse_schema() -> None:
    client = get_clickhouse()
    for ddl in _TABLES.values():
        client.command(ddl)
