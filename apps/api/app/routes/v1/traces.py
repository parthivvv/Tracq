from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role, require_scope
from app.exceptions import NotFoundError
from app.middleware.rate_limit import limiter
from app.repositories.agent_repo import AgentRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.traces import (
    TraceBulkCreate,
    TraceCreate,
    TraceListResponse,
    TraceResponse,
)
from app.feature_flags import FeatureFlags
from app.services.auto_compile import maybe_auto_compile
from app.services.world_model import ingest_trace_to_world_model

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/traces", tags=["traces"])


async def _feed_world_model(org_id: UUID, agent_id: UUID, payload: dict) -> None:
    """Background task: feed trace to World Model. Non-blocking, best-effort."""
    try:
        await ingest_trace_to_world_model(org_id, agent_id, payload)
    except Exception:
        logger.warning("World Model ingestion failed (non-blocking)", exc_info=True)


def _create_evidence_bundle(
    org_id: UUID,
    agent_id: UUID,
    trace_id: str,
    payload_dict: dict,
) -> None:
    """Background task: create immutable EvidenceBundle in S3 + Postgres.

    Only runs when FF_EVIDENCE_BUNDLES is enabled. Sync function
    because it does blocking S3 + Postgres I/O.
    """
    from datetime import UTC, datetime

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import get_settings
    from app.models.evidence import EvidenceBundle, EvidenceBundleStatus
    from app.services.artifact_store import get_artifact_store

    try:
        store = get_artifact_store()
        bundle_data = {
            "version": "1.0",
            "trace_id": trace_id,
            "org_id": str(org_id),
            "agent_id": str(agent_id),
            "captured_at": datetime.now(UTC).isoformat(),
            "trace": payload_dict,
            "tool_calls": payload_dict.get("tool_calls", []),
            "llm_calls": payload_dict.get("llm_calls", []),
        }

        s3_key, sha256, size_bytes = store.put_evidence_bundle(
            org_id, trace_id, bundle_data,
        )

        # Write manifest to Postgres
        settings = get_settings()
        engine = create_engine(settings.database_url_sync, pool_size=1)
        session = sessionmaker(bind=engine)()
        try:
            session.add(
                EvidenceBundle(
                    org_id=org_id,
                    agent_id=agent_id,
                    trace_id=trace_id,
                    status=EvidenceBundleStatus.RECEIVED,
                    s3_key=s3_key,
                    sha256=sha256,
                    size_bytes=size_bytes,
                    manifest={
                        "tool_call_count": len(payload_dict.get("tool_calls", [])),
                        "llm_call_count": len(payload_dict.get("llm_calls", [])),
                        "status": payload_dict.get("status", "ok"),
                    },
                )
            )
            session.commit()
            logger.debug("EvidenceBundle created for trace %s", trace_id)
        finally:
            session.close()
            engine.dispose()
    except Exception:
        logger.warning("EvidenceBundle creation failed for trace %s", trace_id, exc_info=True)


async def _auto_compile_if_failure(
    org_id: UUID,
    agent_id: UUID,
    trace_id: str,
    trace_status: str,
    tool_calls: list[dict],
) -> None:
    """Background task: auto-compile test case from failure trace."""
    import asyncio

    loop = asyncio.get_event_loop()
    try:
        await loop.run_in_executor(
            None,
            maybe_auto_compile,
            org_id,
            agent_id,
            trace_id,
            trace_status,
            tool_calls,
        )
    except Exception:
        logger.warning("Auto-compile failed (non-blocking)", exc_info=True)


@router.post("/", status_code=status.HTTP_201_CREATED)
@limiter.limit("100/minute")
async def ingest_trace(
    request: Request,
    payload: TraceCreate,
    background_tasks: BackgroundTasks,
    user: CurrentUser = require_scope("trace:write"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    agent_repo = AgentRepository(db)
    await agent_repo.get_or_create(user.org_id, payload.agent_id, payload.name)

    repo = TraceRepository(user.org_id)
    repo.insert_trace(payload)

    # 1. Feed to World Model in background
    background_tasks.add_task(
        _feed_world_model,
        user.org_id,
        payload.agent_id,
        payload.model_dump(),
    )

    # 2. Auto-compile test case if this trace is a failure
    background_tasks.add_task(
        _auto_compile_if_failure,
        user.org_id,
        payload.agent_id,
        payload.trace_id,
        payload.status,
        [tc.model_dump() for tc in payload.tool_calls],
    )

    # 3. Create immutable EvidenceBundle (when flag enabled)
    if FeatureFlags.use_evidence_bundles():
        background_tasks.add_task(
            _create_evidence_bundle,
            user.org_id,
            payload.agent_id,
            payload.trace_id,
            payload.model_dump(),
        )

    # 4. Publish real-time event (best-effort, async)
    from app.routes.v1.events import publish_event

    await publish_event(
        str(user.org_id),
        "trace_ingested",
        {
            "trace_id": payload.trace_id,
            "agent_id": str(payload.agent_id),
            "entity_kind": "trace",
            "entity_id": payload.trace_id,
            "title": f"Trace: {payload.name or payload.trace_id[:12]}",
            "summary": f"status={payload.status}",
            "status": payload.status,
            "name": payload.name,
        },
    )

    return {"status": "ok", "trace_id": payload.trace_id}


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
async def ingest_traces_bulk(
    payload: TraceBulkCreate,
    user: CurrentUser = require_scope("trace:write"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    agent_repo = AgentRepository(db)
    repo = TraceRepository(user.org_id)
    for trace in payload.traces:
        await agent_repo.get_or_create(user.org_id, trace.agent_id, trace.name)
        repo.insert_trace(trace)

    # Publish bulk ingest event (one summary event, not per-trace)
    from app.routes.v1.events import publish_event
    await publish_event(str(user.org_id), "traces_bulk_ingested", {
        "entity_kind": "trace",
        "entity_id": "",
        "title": f"Bulk ingest: {len(payload.traces)} trace(s)",
        "summary": f"{len(payload.traces)} traces ingested",
        "status": "ok",
    })

    return {"status": "ok", "count": len(payload.traces)}


@router.get("/", response_model=TraceListResponse)
async def list_traces(
    user: CurrentUser = require_scope("trace:read", "VIEWER"),
    agent_id: UUID | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> TraceListResponse:
    repo = TraceRepository(user.org_id)
    items, next_cursor = repo.list_traces(agent_id=agent_id, limit=limit, cursor=cursor)
    return TraceListResponse(
        items=[TraceResponse(**i) for i in items],
        cursor=next_cursor,
        has_more=next_cursor is not None,
    )


@router.get("/{trace_id}")
async def get_trace(
    trace_id: str,
    user: CurrentUser = require_scope("trace:read", "VIEWER"),
) -> dict:
    repo = TraceRepository(user.org_id)
    detail = repo.get_trace_detail(trace_id)
    if not detail:
        raise NotFoundError("Trace", trace_id)
    return detail
