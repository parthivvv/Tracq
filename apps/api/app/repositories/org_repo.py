from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization


class OrgRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, org_id: UUID) -> Organization | None:
        result = await self.db.execute(
            select(Organization).where(Organization.id == org_id, Organization.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        result = await self.db.execute(
            select(Organization).where(Organization.slug == slug, Organization.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Organization | None:
        result = await self.db.execute(
            select(Organization).where(
                Organization.name == name,
                Organization.deleted_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def create(self, name: str) -> Organization:
        slug = self._slugify(name)
        # Ensure unique slug
        existing = await self.get_by_slug(slug)
        counter = 1
        base_slug = slug
        while existing:
            slug = f"{base_slug}-{counter}"
            existing = await self.get_by_slug(slug)
            counter += 1

        org = Organization(name=name, slug=slug)
        self.db.add(org)
        await self.db.flush()
        return org

    async def update(self, org: Organization, **kwargs: str) -> Organization:
        for key, value in kwargs.items():
            if value is not None:
                setattr(org, key, value)
        await self.db.flush()
        return org

    @staticmethod
    def _slugify(text: str) -> str:
        text = text.lower().strip()
        text = re.sub(r"[^\w\s-]", "", text)
        text = re.sub(r"[\s_]+", "-", text)
        return re.sub(r"-+", "-", text).strip("-")
