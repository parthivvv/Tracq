"""Repository for FalsePositiveMetricSnapshot."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.false_positive_metric import FalsePositiveMetricSnapshot


class FalsePositiveMetricRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_latest(
        self,
        org_id: UUID,
        profile_tier: str,
    ) -> FalsePositiveMetricSnapshot | None:
        """Get the most recently published snapshot for a tier."""
        result = await self.db.execute(
            select(FalsePositiveMetricSnapshot)
            .where(
                FalsePositiveMetricSnapshot.org_id == org_id,
                FalsePositiveMetricSnapshot.profile_tier == profile_tier,
            )
            .order_by(FalsePositiveMetricSnapshot.published_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        org_id: UUID,
        limit: int = 50,
    ) -> list[FalsePositiveMetricSnapshot]:
        result = await self.db.execute(
            select(FalsePositiveMetricSnapshot)
            .where(FalsePositiveMetricSnapshot.org_id == org_id)
            .order_by(FalsePositiveMetricSnapshot.published_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create(
        self,
        org_id: UUID,
        profile_tier: str,
        policy_version: str,
        sample_size: int,
        false_positive_rate: float,
        window_start: object,
        window_end: object,
        published_at: object,
        notes: str = "",
    ) -> FalsePositiveMetricSnapshot:
        snapshot = FalsePositiveMetricSnapshot(
            org_id=org_id,
            profile_tier=profile_tier,
            policy_version=policy_version,
            sample_size=sample_size,
            false_positive_rate=false_positive_rate,
            window_start=window_start,
            window_end=window_end,
            published_at=published_at,
            notes=notes,
        )
        self.db.add(snapshot)
        await self.db.flush()
        return snapshot
