from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.exceptions import BadRequestError
from app.middleware.rate_limit import limiter
from app.schemas.auth import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    ApiKeyListItem,
    ApiKeyListResponse,
    LoginRequest,
    SignupRequest,
    TokenResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(tags=["auth"])

# Allowed scopes that can be requested when creating an API key.
# "*" is deliberately excluded — admin keys must be created through
# a separate privileged flow (not yet implemented).
# Only scopes that are actually wired to require_scope() on routes.
# Do NOT add scopes here until they have a real enforcement point.
_ALLOWED_SCOPES = frozenset({
    "trace:write",    # POST /traces/, POST /traces/bulk
    "trace:read",     # GET /traces/, GET /traces/{id}
    "test:read",      # GET /tests/suites, GET /tests/runs, etc.
    "contract:read",  # GET /contracts/, GET /contracts/{id}, etc.
})


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED, response_model=TokenResponse)
@limiter.limit("10/minute")
async def signup(
    request: Request,
    payload: SignupRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    service = AuthService(db)
    result = await service.signup(
        email=payload.email,
        name=payload.name,
        org_name=payload.org_name,
        password=payload.password,
    )
    return TokenResponse(**result)


@router.post("/auth/login", response_model=TokenResponse)
@limiter.limit("20/minute")
async def login(
    request: Request,
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    service = AuthService(db)
    result = await service.login(
        email=payload.email,
        password=payload.password,
    )
    return TokenResponse(**result)


@router.post(
    "/api-keys",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiKeyCreateResponse,
)
async def create_api_key(
    payload: ApiKeyCreateRequest,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> ApiKeyCreateResponse:
    # Validate requested scopes against allowlist
    invalid_scopes = set(payload.scopes) - _ALLOWED_SCOPES
    if invalid_scopes:
        raise BadRequestError(
            f"Invalid scopes: {', '.join(sorted(invalid_scopes))}. "
            f"Allowed: {', '.join(sorted(_ALLOWED_SCOPES))}."
        )

    service = AuthService(db)
    result = await service.create_api_key(
        org_id=user.org_id,
        name=payload.name,
        scopes=payload.scopes,
    )
    return ApiKeyCreateResponse(**result)


@router.get("/api-keys", response_model=ApiKeyListResponse)
async def list_api_keys(
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> ApiKeyListResponse:
    service = AuthService(db)
    items = await service.list_api_keys(org_id=user.org_id)
    return ApiKeyListResponse(items=[ApiKeyListItem(**i) for i in items])


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: UUID,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = AuthService(db)
    await service.revoke_api_key(org_id=user.org_id, key_id=key_id)
