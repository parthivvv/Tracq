"""Repository for ChangeSets and ChangeSetFiles."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.change_set import ChangeSet, ChangeSetFile, ChangeSetStatus


class ChangeSetRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        org_id: UUID,
        installation_id: UUID,
        repo_owner: str,
        repo_name: str,
        pr_number: int,
        pr_title: str,
        pr_author: str,
        base_sha: str,
        head_sha: str,
    ) -> ChangeSet:
        cs = ChangeSet(
            org_id=org_id,
            installation_id=installation_id,
            repo_owner=repo_owner,
            repo_name=repo_name,
            repo_full_name=f"{repo_owner}/{repo_name}",
            pr_number=pr_number,
            pr_title=pr_title,
            pr_author=pr_author,
            base_sha=base_sha,
            head_sha=head_sha,
        )
        self.db.add(cs)
        await self.db.flush()
        return cs

    async def get(self, change_set_id: UUID, org_id: UUID) -> ChangeSet | None:
        result = await self.db.execute(
            select(ChangeSet).where(
                ChangeSet.id == change_set_id,
                ChangeSet.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_pr_sha(
        self,
        org_id: UUID,
        installation_id: UUID,
        repo_full_name: str,
        pr_number: int,
        head_sha: str,
    ) -> ChangeSet | None:
        result = await self.db.execute(
            select(ChangeSet).where(
                ChangeSet.org_id == org_id,
                ChangeSet.installation_id == installation_id,
                ChangeSet.repo_full_name == repo_full_name,
                ChangeSet.pr_number == pr_number,
                ChangeSet.head_sha == head_sha,
            )
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        org_id: UUID,
        limit: int = 50,
    ) -> list[ChangeSet]:
        result = await self.db.execute(
            select(ChangeSet)
            .where(ChangeSet.org_id == org_id)
            .order_by(ChangeSet.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def update_status(
        self,
        cs: ChangeSet,
        status: ChangeSetStatus,
        error_message: str = "",
    ) -> None:
        cs.status = status
        if error_message:
            cs.error_message = error_message
        await self.db.flush()

    async def set_classification(
        self,
        cs: ChangeSet,
        summary: dict,
    ) -> None:
        cs.classification_summary = summary
        cs.status = ChangeSetStatus.CLASSIFIED
        await self.db.flush()

    async def set_workflow_id(self, cs: ChangeSet, workflow_id: str) -> None:
        cs.workflow_id = workflow_id
        await self.db.flush()

    # --- Files ---

    async def add_files(
        self,
        change_set_id: UUID,
        files: list[dict],
    ) -> None:
        """Upsert changed files for a ChangeSet.

        Uses INSERT ON CONFLICT DO UPDATE so retries/reclassification
        safely overwrite existing rows instead of duplicating.
        """
        for f in files:
            stmt = pg_insert(ChangeSetFile).values(
                change_set_id=change_set_id,
                file_path=f["file_path"],
                change_type=f.get("change_type", "modified"),
                patch_preview=f.get("patch_preview", "")[:5000],
                categories=f.get("categories", []),
                matched_agent_ids=f.get("matched_agent_ids", []),
            ).on_conflict_do_update(
                constraint="uq_change_set_file_path",
                set_={
                    "change_type": f.get("change_type", "modified"),
                    "patch_preview": f.get("patch_preview", "")[:5000],
                    "categories": f.get("categories", []),
                    "matched_agent_ids": f.get("matched_agent_ids", []),
                },
            )
            await self.db.execute(stmt)
        await self.db.flush()

    async def get_files(self, change_set_id: UUID) -> list[ChangeSetFile]:
        result = await self.db.execute(
            select(ChangeSetFile)
            .where(ChangeSetFile.change_set_id == change_set_id)
            .order_by(ChangeSetFile.file_path)
        )
        return list(result.scalars().all())
