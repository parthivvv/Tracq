from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey


class ApiKeyRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        org_id: UUID,
        key_hash: str,
        name: str,
        scopes: list[str] | None = None,
    ) -> ApiKey:
        api_key = ApiKey(
            org_id=org_id,
            key_hash=key_hash,
            name=name,
            scopes=scopes or ["trace:write"],
        )
        self.db.add(api_key)
        await self.db.flush()
        return api_key

    async def get_by_hash(self, key_hash: str) -> ApiKey | None:
        result = await self.db.execute(
            select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.revoked_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def list_for_org(self, org_id: UUID) -> list[ApiKey]:
        result = await self.db.execute(
            select(ApiKey)
            .where(ApiKey.org_id == org_id, ApiKey.revoked_at.is_(None))
            .order_by(ApiKey.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_by_id(self, key_id: UUID, org_id: UUID) -> ApiKey | None:
        result = await self.db.execute(
            select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == org_id)
        )
        return result.scalar_one_or_none()

    async def touch_last_used(self, key_id: UUID) -> None:
        await self.db.execute(
            update(ApiKey).where(ApiKey.id == key_id).values(last_used_at=datetime.now(UTC))
        )

    async def revoke(self, api_key: ApiKey) -> None:
        api_key.revoked_at = datetime.now(UTC)
        await self.db.flush()
