"""FastAPI dependencies for authentication and authorization.

Authentication: who are you? (JWT bearer or API key)
Authorization: what can you do? (role hierarchy for users, scopes for API keys)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import decode_access_token, hash_api_key
from app.database import get_db
from app.exceptions import ForbiddenError, UnauthorizedError
from app.repositories.api_key_repo import ApiKeyRepository
from app.repositories.user_repo import UserRepository

# Role hierarchy — OWNER > ADMIN > MEMBER > VIEWER
_ROLE_LEVEL = {"OWNER": 4, "ADMIN": 3, "MEMBER": 2, "VIEWER": 1}

# API key scope constants — only scopes with real enforcement points.
# Add new scopes here AND wire them to require_scope() on a route.
SCOPE_TRACE_WRITE = "trace:write"
SCOPE_TRACE_READ = "trace:read"
SCOPE_TEST_READ = "test:read"
SCOPE_CONTRACT_READ = "contract:read"
SCOPE_WILDCARD = "*"


@dataclass(frozen=True, slots=True)
class CurrentUser:
    user_id: UUID
    org_id: UUID
    role: str  # "OWNER" | "ADMIN" | "MEMBER" | "VIEWER" | "api_key"
    scopes: tuple[str, ...] = ()  # non-empty only for API key principals


async def _resolve_bearer(token: str) -> CurrentUser:
    try:
        payload = decode_access_token(token)
    except ValueError as e:
        raise UnauthorizedError(str(e)) from e

    return CurrentUser(
        user_id=UUID(payload["sub"]),
        org_id=UUID(payload["org"]),
        role=payload["role"],
    )


async def _resolve_api_key(raw_key: str, db: AsyncSession) -> CurrentUser:
    key_hash = hash_api_key(raw_key)

    api_key_repo = ApiKeyRepository(db)
    api_key = await api_key_repo.get_by_hash(key_hash)
    if not api_key:
        raise UnauthorizedError("Invalid API key")

    await api_key_repo.touch_last_used(api_key.id)

    user_repo = UserRepository(db)
    membership = await user_repo.get_first_membership_for_org(api_key.org_id)
    if not membership:
        raise UnauthorizedError("API key org has no members")

    return CurrentUser(
        user_id=membership.user_id,
        org_id=api_key.org_id,
        role="api_key",
        scopes=tuple(api_key.scopes) if api_key.scopes else (),
    )


async def _resolve_any_principal(
    request: Request,
    db: AsyncSession,
    x_api_key: str | None,
) -> CurrentUser:
    """Internal: resolve any principal type (human or API key)."""
    if x_api_key:
        return await _resolve_api_key(x_api_key, db)

    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return await _resolve_bearer(auth_header[7:])

    raise UnauthorizedError()


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_api_key: str | None = Header(None),
) -> CurrentUser:
    """Resolve the current principal. Rejects API keys by default.

    API keys are only accepted on routes that explicitly use
    require_scope(), which calls _resolve_any_principal directly.
    All other routes (using get_current_user) are human-only.
    """
    user = await _resolve_any_principal(request, db, x_api_key)
    if user.role == "api_key":
        raise ForbiddenError(
            "This endpoint requires a user token. "
            "API keys are only accepted on explicitly scoped endpoints "
            "(e.g., trace ingest)."
        )
    return user


def require_minimum_role(minimum: str):
    """Dependency factory: enforce minimum role for human users.

    OWNER > ADMIN > MEMBER > VIEWER. API keys are rejected — they
    use scope-based auth via require_scope() instead.

    Usage:
        @router.post("/agents/")
        async def create_agent(user: CurrentUser = require_minimum_role("ADMIN")):
    """

    async def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role == "api_key":
            raise ForbiddenError(
                "This endpoint requires a user token, not an API key"
            )
        user_level = _ROLE_LEVEL.get(user.role.upper(), 0)
        required_level = _ROLE_LEVEL.get(minimum.upper(), 0)
        if user_level < required_level:
            raise ForbiddenError(
                f"Requires role '{minimum}' or higher. Your role: '{user.role}'."
            )
        return user

    return Depends(_check)


def require_scope(scope: str, minimum_role: str = "MEMBER"):
    """Dependency factory: enforce scope for API keys AND role for human users.

    This is the ONLY way API keys can access an endpoint. Routes using
    bare `get_current_user` reject API keys entirely.

    Human users must have at least `minimum_role`.
    API keys must carry the required `scope` or "*".

    Usage:
        @router.post("/traces/")
        async def ingest_trace(user: CurrentUser = require_scope("trace:write")):

        @router.get("/traces/")
        async def list_traces(user: CurrentUser = require_scope("trace:read", "VIEWER")):
    """

    async def _check(
        request: Request,
        db: AsyncSession = Depends(get_db),
        x_api_key: str | None = Header(None),
    ) -> CurrentUser:
        user = await _resolve_any_principal(request, db, x_api_key)

        if user.role == "api_key":
            if SCOPE_WILDCARD in user.scopes or scope in user.scopes:
                return user
            raise ForbiddenError(
                f"API key missing required scope '{scope}'. "
                f"Key scopes: {', '.join(user.scopes) or 'none'}."
            )

        # Human user — enforce minimum role
        user_level = _ROLE_LEVEL.get(user.role.upper(), 0)
        required_level = _ROLE_LEVEL.get(minimum_role.upper(), 0)
        if user_level < required_level:
            raise ForbiddenError(
                f"Requires role '{minimum_role}' or higher. Your role: '{user.role}'."
            )
        return user

    return Depends(_check)
