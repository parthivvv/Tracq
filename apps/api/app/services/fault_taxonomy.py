"""Structured fault taxonomy from ClickHouse production data.

Deterministic. No LLM calls. No hallucinations.
Queries actual error patterns (status codes, error messages, latencies)
and maps them to fault types for simulation.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from clickhouse_connect.driver.client import Client

from app.clickhouse import get_clickhouse


def get_fault_taxonomy(
    org_id: UUID,
    agent_id: UUID,
) -> dict[str, list[dict[str, Any]]]:
    """Get per-tool fault specs from actual production error data.

    Returns: { tool_name: [ {fault_type, parameters, frequency, source} ] }
    """
    client: Client = get_clickhouse()
    params = {"org_id": str(org_id), "agent_id": str(agent_id)}

    result = client.query(
        """
        SELECT
            tool_name,
            status_code,
            error,
            count() as frequency,
            quantile(0.95)(latency_ms) as p95_latency
        FROM tool_calls
        WHERE org_id = {org_id:UUID}
          AND agent_id = {agent_id:UUID}
          AND (status_code >= 400 OR error != '')
          AND started_at > now() - INTERVAL 30 DAY
        GROUP BY tool_name, status_code, error
        ORDER BY frequency DESC
        LIMIT 200
        """,
        parameters=params,
    )

    taxonomy: dict[str, list[dict[str, Any]]] = {}

    for row in result.result_rows:
        tool_name = str(row[0])
        status_code = int(row[1])
        error_msg = str(row[2])
        frequency = int(row[3])
        p95_latency = float(row[4])

        fault_type = _status_to_fault_type(status_code, error_msg)
        fault_params = _build_fault_params(
            fault_type,
            status_code,
            p95_latency,
        )

        taxonomy.setdefault(tool_name, []).append(
            {
                "fault_type": fault_type,
                "parameters": fault_params,
                "frequency": frequency,
                "status_code": status_code,
                "error_message": error_msg[:200],
                "p95_latency_ms": p95_latency,
                "source": "production",
            }
        )

    return taxonomy


def _status_to_fault_type(status_code: int, error_msg: str) -> str:
    """Deterministic mapping from HTTP status to fault type."""
    if status_code == 429:
        return "rate_limit"
    if status_code in (504, 408):
        return "timeout"
    if status_code == 403:
        return "permission_denied"
    if status_code >= 500:
        return "server_error"
    if status_code == 206:
        return "partial_failure"
    if status_code == 404:
        return "empty_response"

    msg = error_msg.lower()
    if any(w in msg for w in ("timeout", "timed out", "deadline")):
        return "timeout"
    if any(w in msg for w in ("rate", "throttl", "quota", "429")):
        return "rate_limit"
    if any(w in msg for w in ("schema", "field", "missing key")):
        return "schema_drift"
    if any(w in msg for w in ("invalid type", "expected", "not a")):
        return "type_mismatch"
    if any(w in msg for w in ("empty", "no results", "not found")):
        return "empty_response"

    return "server_error"


def _build_fault_params(
    fault_type: str,
    status_code: int,
    p95_latency: float,
) -> dict[str, Any]:
    """Build realistic fault parameters from production data."""
    params: dict[str, Any] = {"observed_status_code": status_code}

    if fault_type == "rate_limit":
        params["retry_after_s"] = 30
    elif fault_type == "timeout":
        params["delay_ms"] = max(int(p95_latency * 2), 5000)
    elif fault_type == "slow_response":
        params["delay_ms"] = max(int(p95_latency * 3), 2000)

    return params
