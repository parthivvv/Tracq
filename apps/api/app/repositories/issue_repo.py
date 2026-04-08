"""Repository for Issues, Clusters, and RemediationPlans."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.issue import (
    Cluster,
    ClusterStatus,
    Issue,
    IssueStatus,
    RemediationPlan,
    RemediationStatus,
)


class IssueRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # --- Issues ---

    async def upsert_by_fingerprint(
        self,
        org_id: UUID,
        fingerprint: str,
        title: str,
        description: str = "",
        severity: str = "medium",
        affected_agent_ids: list | None = None,
        linked_change_set_ids: list | None = None,
        linked_run_ids: list | None = None,
        evidence_summary: dict | None = None,
    ) -> tuple[Issue, bool]:
        """Concurrency-safe upsert by (org_id, fingerprint).

        Uses INSERT ON CONFLICT to avoid race conditions when multiple
        Temporal workflows process similar regressions in parallel.
        """
        values = {
            "org_id": org_id,
            "fingerprint": fingerprint,
            "title": title,
            "description": description,
            "severity": severity,
            "affected_agent_ids": affected_agent_ids or [],
            "linked_change_set_ids": linked_change_set_ids or [],
            "linked_run_ids": linked_run_ids or [],
            "evidence_summary": evidence_summary or {},
        }

        # On conflict: increment count, merge links, conditionally reopen,
        # update evidence. Uses JSONB || for merging arrays (not array_cat).
        from sqlalchemy import case as sa_case
        from sqlalchemy import cast
        from sqlalchemy.dialects.postgresql import JSONB as JSONB_TYPE

        update_set: dict = {
            "occurrence_count": Issue.occurrence_count + 1,
            "evidence_summary": evidence_summary or {},
            # Only reopen if currently RESOLVED — preserve INVESTIGATING/MITIGATED state
            "status": sa_case(
                (Issue.status == IssueStatus.RESOLVED, IssueStatus.OPEN),
                else_=Issue.status,
            ),
        }
        # Merge linked IDs using JSONB || operator (cast to JSONB, not JSON)
        if linked_change_set_ids:
            update_set["linked_change_set_ids"] = Issue.linked_change_set_ids.concat(
                cast(linked_change_set_ids, JSONB_TYPE)
            )
        if linked_run_ids:
            update_set["linked_run_ids"] = Issue.linked_run_ids.concat(
                cast(linked_run_ids, JSONB_TYPE)
            )
        if affected_agent_ids:
            update_set["affected_agent_ids"] = Issue.affected_agent_ids.concat(
                cast(affected_agent_ids, JSONB_TYPE)
            )

        stmt = pg_insert(Issue).values(**values).on_conflict_do_update(
            constraint="uq_issue_org_fingerprint",
            set_=update_set,
        ).returning(Issue.id, Issue.occurrence_count)

        result = await self.db.execute(stmt)
        row = result.one()
        await self.db.flush()

        is_new = row.occurrence_count == 1
        issue = await self.db.get(Issue, row.id)
        return issue, is_new

    async def get_by_fingerprint(self, org_id: UUID, fingerprint: str) -> Issue | None:
        result = await self.db.execute(
            select(Issue).where(
                Issue.org_id == org_id,
                Issue.fingerprint == fingerprint,
                Issue.status != IssueStatus.RESOLVED,
            )
        )
        return result.scalar_one_or_none()

    async def get(self, issue_id: UUID, org_id: UUID) -> Issue | None:
        result = await self.db.execute(
            select(Issue).where(Issue.id == issue_id, Issue.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: UUID, limit: int = 50) -> list[Issue]:
        result = await self.db.execute(
            select(Issue)
            .where(Issue.org_id == org_id)
            .order_by(Issue.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    # --- Clusters ---

    async def upsert_cluster(
        self,
        org_id: UUID,
        fingerprint: str,
        title: str,
        description: str = "",
        affected_agent_ids: list | None = None,
    ) -> tuple[Cluster, bool]:
        """Concurrency-safe upsert by (org_id, fingerprint)."""
        values = {
            "org_id": org_id,
            "fingerprint": fingerprint,
            "title": title,
            "description": description,
            "affected_agent_ids": affected_agent_ids or [],
            "issue_count": 1,
        }

        from sqlalchemy import case as sa_case

        stmt = pg_insert(Cluster).values(**values).on_conflict_do_update(
            constraint="uq_cluster_org_fingerprint",
            set_={
                "issue_count": Cluster.issue_count + 1,
                # Only reactivate from RETIRED/MERGED — preserve FORMING/ACTIVE state
                "status": sa_case(
                    (Cluster.status.in_([ClusterStatus.RETIRED, ClusterStatus.MERGED]),
                     ClusterStatus.ACTIVE),
                    else_=Cluster.status,
                ),
            },
        ).returning(Cluster.id, Cluster.issue_count)

        result = await self.db.execute(stmt)
        row = result.one()
        await self.db.flush()

        is_new = row.issue_count == 1
        cluster = await self.db.get(Cluster, row.id)
        return cluster, is_new

    async def get_cluster(self, cluster_id: UUID, org_id: UUID) -> Cluster | None:
        result = await self.db.execute(
            select(Cluster).where(Cluster.id == cluster_id, Cluster.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def get_cluster_by_fingerprint(self, org_id: UUID, fingerprint: str) -> Cluster | None:
        result = await self.db.execute(
            select(Cluster).where(
                Cluster.org_id == org_id,
                Cluster.fingerprint == fingerprint,
                Cluster.status.in_([ClusterStatus.FORMING, ClusterStatus.ACTIVE]),
            )
        )
        return result.scalar_one_or_none()

    async def list_clusters(self, org_id: UUID, limit: int = 50) -> list[Cluster]:
        result = await self.db.execute(
            select(Cluster)
            .where(Cluster.org_id == org_id)
            .order_by(Cluster.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    # --- Remediation Plans ---

    async def create_remediation(
        self,
        org_id: UUID,
        issue_id: UUID | None = None,
        cluster_id: UUID | None = None,
        hypotheses: list | None = None,
        suggested_test_additions: list | None = None,
        suggested_contract_changes: list | None = None,
        summary: str = "",
    ) -> RemediationPlan:
        plan = RemediationPlan(
            org_id=org_id,
            issue_id=issue_id,
            cluster_id=cluster_id,
            hypotheses=hypotheses or [],
            suggested_test_additions=suggested_test_additions or [],
            suggested_contract_changes=suggested_contract_changes or [],
            summary=summary,
        )
        self.db.add(plan)
        await self.db.flush()
        return plan
