"""Cluster read routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.issue_repo import IssueRepository

router = APIRouter(prefix="/clusters", tags=["clusters"])


@router.get("/")
async def list_clusters(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    repo = IssueRepository(db)
    clusters = await repo.list_clusters(user.org_id, limit=limit)
    return {"items": [_cluster_response(c) for c in clusters]}


@router.get("/{cluster_id}")
async def get_cluster(
    cluster_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = IssueRepository(db)
    cluster = await repo.get_cluster(cluster_id, user.org_id)
    if not cluster:
        raise NotFoundError("Cluster", str(cluster_id))
    return _cluster_response(cluster)


def _cluster_response(c: Any) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "org_id": str(c.org_id),
        "fingerprint": c.fingerprint,
        "title": c.title,
        "description": c.description,
        "status": c.status.value if hasattr(c.status, "value") else str(c.status),
        "affected_agent_ids": c.affected_agent_ids,
        "issue_count": c.issue_count,
        "summary": c.summary,
        "created_at": c.created_at.isoformat() if c.created_at else "",
    }
