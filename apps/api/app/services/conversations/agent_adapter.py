"""Agent adapter — sends messages to the agent under test and captures responses.

Supports:
- HTTP endpoint (any agent with a REST API)
- Future: WebSocket, gRPC, Python function, LangServe
"""

from __future__ import annotations

import ipaddress
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("tracq.conversations")


def _validate_endpoint(url: str) -> None:
    """Validate that the endpoint URL is not targeting internal/private networks.

    Blocks SSRF attacks by rejecting:
    - Private IP ranges (10.x, 172.16-31.x, 192.168.x)
    - Loopback (127.x, ::1)
    - Link-local (169.254.x, metadata endpoints)
    - Non-HTTP(S) schemes
    """
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Invalid scheme '{parsed.scheme}'. Only http/https allowed.")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("URL must have a hostname")

    # Block common internal hostnames
    blocked_hostnames = {
        "localhost",
        "metadata.google.internal",
        "metadata.google",
        "169.254.169.254",
    }
    if hostname.lower() in blocked_hostnames:
        raise ValueError(f"Blocked hostname: {hostname}")

    # Try to parse as IP and check if private
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError(f"Blocked private/internal IP: {hostname}")
    except ValueError as e:
        if "Blocked" in str(e):
            raise
        # Not an IP address — it's a hostname, allow it
        # (DNS-based SSRF requires network-level protection)


@dataclass
class AgentResponse:
    """Response from the agent under test."""

    message: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_response: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    error: str = ""


class HTTPAgentAdapter:
    """Calls the agent via HTTP POST.

    Expected agent API contract:
    POST {endpoint}
    Body: {"message": "user text", "session_id": "xxx", "metadata": {...}}
    Response: {"message": "agent text", "tool_calls": [...]}

    Also supports common variations:
    - {"messages": [{"role": "user", "content": "..."}]}
    - {"input": "user text"}
    """

    def __init__(
        self,
        endpoint: str,
        headers: dict[str, str] | None = None,
        timeout: float = 60.0,
    ) -> None:
        _validate_endpoint(endpoint)
        self.endpoint = endpoint
        self.headers = headers or {}
        self.timeout = timeout
        self._client = httpx.AsyncClient(
            timeout=timeout,
            headers=self.headers,
        )

    async def send_message(
        self,
        message: str,
        session_id: str,
        turn: int,
        conversation_history: list[dict[str, str]] | None = None,
    ) -> AgentResponse:
        """Send a message to the agent and return its response."""
        start = time.monotonic()

        # Build request body — try the most common format first
        body: dict[str, Any] = {
            "message": message,
            "session_id": session_id,
            "metadata": {"tracq_test": True, "turn": turn},
        }

        # Also include conversation history for agents that need it
        if conversation_history:
            body["messages"] = conversation_history + [
                {"role": "user", "content": message},
            ]

        try:
            response = await self._client.post(self.endpoint, json=body)
            latency = int((time.monotonic() - start) * 1000)

            if response.status_code >= 400:
                return AgentResponse(
                    message="",
                    latency_ms=latency,
                    error=f"HTTP {response.status_code}: {response.text[:500]}",
                    raw_response={"status_code": response.status_code},
                )

            data = response.json()
            agent_message = (
                data.get("message")
                or data.get("response")
                or data.get("output")
                or data.get("content")
                or str(data)
            )
            tool_calls = data.get("tool_calls", [])

            return AgentResponse(
                message=agent_message,
                tool_calls=tool_calls,
                raw_response=data,
                latency_ms=latency,
            )

        except httpx.TimeoutException:
            latency = int((time.monotonic() - start) * 1000)
            return AgentResponse(
                message="",
                latency_ms=latency,
                error=f"Agent timed out after {self.timeout}s",
            )
        except Exception as e:
            latency = int((time.monotonic() - start) * 1000)
            return AgentResponse(
                message="",
                latency_ms=latency,
                error=str(e)[:500],
            )

    async def close(self) -> None:
        await self._client.aclose()
