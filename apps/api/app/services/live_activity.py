"""Live activity service — Redis-backed event transport.

Provides org-scoped event publishing and subscription for the
live dashboard. Events are ephemeral (pub/sub, not persisted).

The REST snapshot remains the source of truth. SSE is for live
deltas after load/reconnect.

Publishing failure must not break primary flows.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import asdict, dataclass, field
from typing import Any

import redis.asyncio as aioredis

from app.config import get_settings

logger = logging.getLogger("tracq.live_activity")

_redis_client: aioredis.Redis | None = None


def _channel_name(org_id: str) -> str:
    return f"tracq:events:{org_id}"


async def _get_redis() -> aioredis.Redis:
    """Get or create the async Redis client for live activity."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
        )
    return _redis_client


@dataclass
class LiveEvent:
    """Stable event envelope for the live dashboard."""

    id: str = ""
    type: str = ""  # trace_ingested, run_started, run_completed, ...
    occurred_at: float = 0.0
    org_id: str = ""
    entity_kind: str = ""  # trace, test_run, proactive_scenario, gate_decision, issue, ...
    entity_id: str = ""
    status: str = ""
    severity: str = "info"  # info, warning, error
    title: str = ""
    summary: str = ""
    # Optional related IDs for drill-down
    agent_id: str = ""
    trace_id: str = ""
    run_id: str = ""
    scenario_id: str = ""
    change_set_id: str = ""
    issue_id: str = ""
    gate_decision_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v}


def build_event(
    type: str,
    org_id: str,
    entity_kind: str,
    entity_id: str,
    title: str,
    summary: str = "",
    status: str = "",
    severity: str = "info",
    **related_ids: str,
) -> LiveEvent:
    """Build a LiveEvent with auto-generated id and timestamp."""
    return LiveEvent(
        id=str(uuid.uuid4())[:12],
        type=type,
        occurred_at=time.time(),
        org_id=org_id,
        entity_kind=entity_kind,
        entity_id=entity_id,
        status=status,
        severity=severity,
        title=title,
        summary=summary,
        **{k: v for k, v in related_ids.items() if v},
    )


async def publish_live_event(event: LiveEvent) -> None:
    """Publish a live event to the org's Redis channel.

    Best-effort: publishing failure does not propagate.
    """
    try:
        r = await _get_redis()
        channel = _channel_name(event.org_id)
        await r.publish(channel, json.dumps(event.to_dict()))
    except Exception:
        logger.warning("Failed to publish live event", exc_info=True)


def publish_live_event_sync(event: LiveEvent) -> None:
    """Sync version for Temporal worker activities.

    Uses a separate sync Redis client. Best-effort.
    """
    try:
        import redis

        settings = get_settings()
        r = redis.from_url(settings.redis_url, decode_responses=True)
        channel = _channel_name(event.org_id)
        r.publish(channel, json.dumps(event.to_dict()))
        r.close()
    except Exception:
        logger.warning("Failed to publish live event (sync)", exc_info=True)


async def subscribe_to_org_events(
    org_id: str,
) -> AsyncGenerator[LiveEvent, None]:
    """Subscribe to live events for an org via Redis pub/sub.

    Yields LiveEvent objects as they arrive. Sends keepalive
    pings every 25 seconds on idle connections.
    """
    import asyncio

    r = await _get_redis()
    pubsub = r.pubsub()
    channel = _channel_name(org_id)
    await pubsub.subscribe(channel)

    last_event_time = time.time()
    KEEPALIVE_INTERVAL = 25.0

    try:
        while True:
            try:
                msg = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True, timeout=5.0),
                    timeout=6.0,
                )
                if msg and msg["type"] == "message":
                    last_event_time = time.time()
                    try:
                        data = json.loads(msg["data"])
                        yield LiveEvent(**{
                            k: data[k] for k in LiveEvent.__dataclass_fields__
                            if k in data
                        })
                    except (json.JSONDecodeError, TypeError):
                        continue
            except asyncio.TimeoutError:
                pass

            # Send keepalive if no real event for KEEPALIVE_INTERVAL
            if time.time() - last_event_time >= KEEPALIVE_INTERVAL:
                last_event_time = time.time()
                yield LiveEvent(
                    id="keepalive",
                    type="ping",
                    occurred_at=time.time(),
                    org_id=org_id,
                )
    except asyncio.CancelledError:
        pass
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.close()
