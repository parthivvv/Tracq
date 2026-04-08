"""Issue read routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.issue_repo import IssueRepository

router = APIRouter(prefix="/issues", tags=["issues"])


@router.get("/")
async def list_issues(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    repo = IssueRepository(db)
    issues = await repo.list_for_org(user.org_id, limit=limit)
    return {"items": [_issue_response(i) for i in issues]}


@router.get("/{issue_id}")
async def get_issue(
    issue_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = IssueRepository(db)
    issue = await repo.get(issue_id, user.org_id)
    if not issue:
        raise NotFoundError("Issue", str(issue_id))
    return _issue_response(issue)


def _issue_response(i: Any) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "org_id": str(i.org_id),
        "fingerprint": i.fingerprint,
        "title": i.title,
        "description": i.description,
        "severity": i.severity.value if hasattr(i.severity, "value") else str(i.severity),
        "status": i.status.value if hasattr(i.status, "value") else str(i.status),
        "affected_agent_ids": i.affected_agent_ids,
        "linked_change_set_ids": i.linked_change_set_ids,
        "linked_run_ids": i.linked_run_ids,
        "evidence_summary": i.evidence_summary,
        "occurrence_count": i.occurrence_count,
        "cluster_id": str(i.cluster_id) if i.cluster_id else None,
        "created_at": i.created_at.isoformat() if i.created_at else "",
    }
