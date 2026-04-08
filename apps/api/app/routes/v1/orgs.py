from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.org_repo import OrgRepository
from app.repositories.user_repo import UserRepository
from app.schemas.org import MemberListResponse, MemberResponse, OrgResponse, OrgUpdateRequest

router = APIRouter(prefix="/orgs", tags=["organizations"])


@router.get("/current", response_model=OrgResponse)
async def get_current_org(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgResponse:
    repo = OrgRepository(db)
    org = await repo.get_by_id(user.org_id)
    if not org:
        raise NotFoundError("Organization", str(user.org_id))
    return OrgResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        plan=org.plan,
        created_at=org.created_at.isoformat(),
    )


@router.patch("/current", response_model=OrgResponse)
async def update_current_org(
    payload: OrgUpdateRequest,
    user: CurrentUser = require_minimum_role("OWNER"),
    db: AsyncSession = Depends(get_db),
) -> OrgResponse:
    repo = OrgRepository(db)
    org = await repo.get_by_id(user.org_id)
    if not org:
        raise NotFoundError("Organization", str(user.org_id))
    org = await repo.update(org, **(payload.model_dump(exclude_none=True)))
    return OrgResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        plan=org.plan,
        created_at=org.created_at.isoformat(),
    )


@router.get("/current/members", response_model=MemberListResponse)
async def list_members(
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> MemberListResponse:
    user_repo = UserRepository(db)
    rows = await user_repo.get_memberships_with_users(user.org_id)
    return MemberListResponse(
        items=[
            MemberResponse(
                user_id=u.id,
                email=u.email,
                name=u.name,
                role=m.role.value,
            )
            for m, u in rows
        ]
    )
