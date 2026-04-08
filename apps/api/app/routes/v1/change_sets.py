"""ChangeSet read routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.models.change_set import ChangeSet, ChangeSetFile

router = APIRouter(prefix="/change-sets", tags=["change-sets"])


@router.get("/")
async def list_change_sets(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    result = await db.execute(
        select(ChangeSet)
        .where(ChangeSet.org_id == user.org_id)
        .order_by(ChangeSet.created_at.desc())
        .limit(limit)
    )
    items = list(result.scalars().all())
    return {"items": [_cs_response(cs) for cs in items]}


@router.get("/{change_set_id}")
async def get_change_set(
    change_set_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await db.execute(
        select(ChangeSet).where(
            ChangeSet.id == change_set_id,
            ChangeSet.org_id == user.org_id,
        )
    )
    cs = result.scalar_one_or_none()
    if not cs:
        raise NotFoundError("ChangeSet", str(change_set_id))
    return _cs_response(cs)


@router.get("/{change_set_id}/files")
async def get_change_set_files(
    change_set_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # Verify ownership via a join on org_id
    result = await db.execute(
        select(ChangeSetFile)
        .join(ChangeSet, ChangeSetFile.change_set_id == ChangeSet.id)
        .where(
            ChangeSetFile.change_set_id == change_set_id,
            ChangeSet.org_id == user.org_id,
        )
        .order_by(ChangeSetFile.file_path)
    )
    files = list(result.scalars().all())
    if not files:
        # Distinguish empty files from missing ChangeSet
        cs_exists = await db.execute(
            select(ChangeSet.id).where(
                ChangeSet.id == change_set_id,
                ChangeSet.org_id == user.org_id,
            )
        )
        if not cs_exists.scalar_one_or_none():
            raise NotFoundError("ChangeSet", str(change_set_id))
    return {
        "items": [
            {
                "id": str(f.id),
                "file_path": f.file_path,
                "change_type": f.change_type,
                "categories": f.categories,
                "matched_agent_ids": f.matched_agent_ids,
                "patch_preview": f.patch_preview[:500],
            }
            for f in files
        ]
    }


def _cs_response(cs: ChangeSet) -> dict[str, Any]:
    return {
        "id": str(cs.id),
        "org_id": str(cs.org_id),
        "installation_id": str(cs.installation_id),
        "repo_full_name": cs.repo_full_name,
        "pr_number": cs.pr_number,
        "pr_title": cs.pr_title,
        "pr_author": cs.pr_author,
        "base_sha": cs.base_sha,
        "head_sha": cs.head_sha,
        "status": cs.status.value if hasattr(cs.status, "value") else str(cs.status),
        "classification_summary": cs.classification_summary,
        "workflow_id": cs.workflow_id,
        "error_message": cs.error_message,
        "created_at": cs.created_at.isoformat() if cs.created_at else "",
    }
