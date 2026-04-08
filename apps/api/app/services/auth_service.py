from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token, generate_api_key, hash_password, verify_password
from app.exceptions import ConflictError, NotFoundError, UnauthorizedError
from app.models.user import Role
from app.repositories.api_key_repo import ApiKeyRepository
from app.repositories.org_repo import OrgRepository
from app.repositories.user_repo import UserRepository


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.users = UserRepository(db)
        self.orgs = OrgRepository(db)
        self.api_keys = ApiKeyRepository(db)

    async def signup(
        self,
        email: str,
        name: str,
        org_name: str,
        password: str,
    ) -> dict:
        """Create a new user and organization.

        Password is always required and hashed. If an empty password
        somehow reaches here, Pydantic should have already rejected it.
        """
        existing = await self.users.get_by_email(email)
        if existing:
            raise ConflictError(f"User with email {email} already exists")

        pwd_hash = hash_password(password)
        user = await self.users.create(email=email, name=name, password_hash=pwd_hash)
        org = await self.orgs.create(name=org_name)
        await self.users.create_membership(user.id, org.id, Role.OWNER)

        token = create_access_token(user.id, org.id, Role.OWNER.value)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user_id": user.id,
            "org_id": org.id,
        }

    async def login(self, email: str, password: str) -> dict:
        """Authenticate a user by email and password.

        Always verifies password. If the user has no password_hash
        (legacy account), a clear error is returned directing them
        to reset their password.
        """
        user = await self.users.get_by_email(email)
        if not user:
            raise NotFoundError("User", email)

        # Always verify password — no silent bypass for legacy accounts
        if not user.password_hash:
            raise UnauthorizedError(
                "Password not set — contact your administrator to reset your account"
            )
        if not verify_password(password, user.password_hash):
            raise UnauthorizedError("Invalid password")

        # Deterministic membership selection — oldest first
        membership = await self.users.get_primary_membership(user.id)
        if not membership:
            raise NotFoundError("No organization found for user")

        token = create_access_token(user.id, membership.org_id, membership.role.value)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user_id": user.id,
            "org_id": membership.org_id,
        }

    async def create_api_key(
        self,
        org_id: UUID,
        name: str,
        scopes: list[str] | None = None,
    ) -> dict:
        raw_key, key_hash = generate_api_key()
        api_key = await self.api_keys.create(
            org_id=org_id,
            key_hash=key_hash,
            name=name,
            scopes=scopes,
        )
        return {
            "id": api_key.id,
            "name": api_key.name,
            "key": raw_key,
            "created_at": api_key.created_at.isoformat(),
        }

    async def list_api_keys(self, org_id: UUID) -> list[dict]:
        keys = await self.api_keys.list_for_org(org_id)
        return [
            {
                "id": k.id,
                "name": k.name,
                "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                "created_at": k.created_at.isoformat(),
            }
            for k in keys
        ]

    async def revoke_api_key(self, org_id: UUID, key_id: UUID) -> None:
        api_key = await self.api_keys.get_by_id(key_id, org_id)
        if not api_key:
            raise NotFoundError("API Key", str(key_id))
        await self.api_keys.revoke(api_key)
