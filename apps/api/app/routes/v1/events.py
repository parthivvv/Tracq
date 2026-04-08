"""Server-Sent Events for real-time dashboard updates.

Uses Redis pub/sub for cross-process event delivery.
The frontend connects using authenticated fetch() streaming
(not native EventSource, which cannot send Authorization headers).

Events are org-scoped. The REST dashboard snapshot is authoritative;
SSE provides live deltas after initial load/reconnect.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.dependencies import CurrentUser, get_current_user
from app.services.live_activity import (
    LiveEvent,
    build_event,
    publish_live_event,
    subscribe_to_org_events,
)

logger = logging.getLogger("tracq.events")

router = APIRouter(prefix="/events", tags=["events"])


async def publish_event(org_id: str, event_type: str, data: dict[str, Any]) -> None:
    """Publish a live event. Bridge from existing callers to Redis transport."""
    event = build_event(
        type=event_type,
        org_id=org_id,
        entity_kind=data.get("entity_kind", ""),
        entity_id=data.get("entity_id", data.get("trace_id", "")),
        title=data.get("title", event_type),
        summary=data.get("summary", ""),
        status=data.get("status", ""),
        severity=data.get("severity", "info"),
        agent_id=data.get("agent_id", ""),
        trace_id=data.get("trace_id", ""),
        run_id=data.get("run_id", ""),
        scenario_id=data.get("scenario_id", ""),
    )
    await publish_live_event(event)


async def _sse_stream(org_id: str) -> AsyncGenerator[str, None]:
    """Generate SSE frames from Redis pub/sub."""
    yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"

    async for event in subscribe_to_org_events(org_id):
        if event.type == "ping":
            yield f"event: ping\ndata: {json.dumps({'ts': event.occurred_at})}\n\n"
        else:
            yield f"event: {event.type}\ndata: {json.dumps(event.to_dict())}\n\n"


@router.get("/stream")
async def event_stream(
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> StreamingResponse:
    """SSE endpoint for real-time dashboard updates.

    Uses Redis pub/sub for cross-process delivery.
    Connect with authenticated fetch() streaming, not native EventSource.
    """
    return StreamingResponse(
        _sse_stream(str(user.org_id)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
