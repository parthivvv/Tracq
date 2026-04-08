from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role, require_scope
from app.services.test_service import TestService
from app.services.traceforge import detect_regression_candidates

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tests", tags=["tests"])


@router.post(
    "/compile/{agent_id}/{trace_id}",
    status_code=status.HTTP_201_CREATED,
)
async def compile_test_from_trace(
    agent_id: UUID,
    trace_id: str,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = TestService(db)
    return await service.compile_from_trace(user.org_id, agent_id, trace_id)


@router.get("/candidates/{agent_id}")
async def detect_candidates(
    agent_id: UUID,
    user: CurrentUser = require_scope("test:read", "VIEWER"),
) -> dict:
    return {"candidates": detect_regression_candidates(user.org_id, agent_id)}


@router.get("/suites")
async def list_suites(
    user: CurrentUser = require_scope("test:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = TestService(db)
    suites = await service.list_suites(user.org_id)
    return {"items": suites}


@router.get("/suites/{suite_id}")
async def get_suite(
    suite_id: UUID,
    user: CurrentUser = require_scope("test:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = TestService(db)
    return await service.get_suite(user.org_id, suite_id)


@router.post("/suites/{suite_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def run_suite(
    suite_id: UUID,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    import asyncio

    from app.feature_flags import FeatureFlags

    service = TestService(db)
    run = await service.create_pending_run(user.org_id, suite_id)

    if FeatureFlags.use_temporal_workflow():
        # Durable execution via Temporal — survives API restarts
        from app.config import get_settings
        from app.temporal import get_temporal_client

        settings = get_settings()
        client = await get_temporal_client()

        from app.workflows_shared import SuiteRunInput

        await client.start_workflow(
            "SuiteRunWorkflow",
            SuiteRunInput(
                org_id=str(user.org_id),
                suite_id=str(suite_id),
                run_id=str(run.id),
                trigger="manual",
            ),
            id=f"suite-run-{run.id}",
            task_queue=settings.temporal_task_queue,
        )
    else:
        # Legacy path: fire-and-forget asyncio (preserved for rollback)
        loop = asyncio.get_running_loop()

        async def _run_and_handle_errors() -> None:
            try:
                await loop.run_in_executor(
                    None,
                    service.run_suite_sync,
                    user.org_id,
                    suite_id,
                    str(run.id),
                )
            except Exception:
                logger.exception("Suite run %s failed", run.id)

        asyncio.create_task(_run_and_handle_errors())

    # Publish live event for suite run dispatch
    from app.routes.v1.events import publish_event
    await publish_event(str(user.org_id), "run_dispatched", {
        "entity_kind": "test_run",
        "entity_id": str(run.id),
        "title": f"Suite run dispatched",
        "status": "pending",
        "run_id": str(run.id),
    })

    return {
        "id": str(run.id),
        "status": "pending",
        "suite_id": str(suite_id),
        "message": "Suite run dispatched. Poll GET /tests/runs/{id} for status.",
    }


@router.get("/runs/{run_id}")
async def get_run(
    run_id: UUID,
    user: CurrentUser = require_scope("test:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = TestService(db)
    return await service.get_run(user.org_id, run_id)


@router.get("/runs/{run_id}/results")
async def get_run_results(
    run_id: UUID,
    user: CurrentUser = require_scope("test:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = TestService(db)
    results = await service.get_run_results(user.org_id, run_id)
    return {"items": results}
