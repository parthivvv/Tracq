from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import Membership, Role, User


class UserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: UUID) -> User | None:
        result = await self.db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def create(
        self,
        email: str,
        name: str,
        password_hash: str | None = None,
    ) -> User:
        user = User(email=email, name=name, password_hash=password_hash)
        self.db.add(user)
        await self.db.flush()
        return user

    async def get_membership(self, user_id: UUID, org_id: UUID) -> Membership | None:
        result = await self.db.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_membership(
        self, user_id: UUID, org_id: UUID, role: Role = Role.MEMBER
    ) -> Membership:
        membership = Membership(user_id=user_id, org_id=org_id, role=role)
        self.db.add(membership)
        await self.db.flush()
        return membership

    async def get_primary_membership(self, user_id: UUID) -> Membership | None:
        """Get the user's primary (oldest) membership. Deterministic ordering."""
        result = await self.db.execute(
            select(Membership)
            .where(Membership.user_id == user_id)
            .order_by(Membership.created_at.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_first_membership_for_org(self, org_id: UUID) -> Membership | None:
        """Get the oldest membership for an org. Deterministic ordering."""
        result = await self.db.execute(
            select(Membership)
            .where(Membership.org_id == org_id)
            .order_by(Membership.created_at.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_memberships_with_users(self, org_id: UUID) -> list[tuple[Membership, User]]:
        result = await self.db.execute(
            select(Membership, User)
            .join(User, Membership.user_id == User.id)
            .where(Membership.org_id == org_id)
            .order_by(Membership.created_at)
        )
        return list(result.tuples().all())
