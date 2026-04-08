from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role, require_scope
from app.schemas.contracts import (
    ContractDiffResponse,
    ContractListResponse,
    ContractResponse,
    ContractUpdateRequest,
)
from app.services.contract_service import ContractService

router = APIRouter(prefix="/contracts", tags=["contracts"])


@router.get("/", response_model=ContractListResponse)
async def list_contracts(
    user: CurrentUser = require_scope("contract:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> ContractListResponse:
    service = ContractService(db)
    items = await service.list_contracts(user.org_id)
    return ContractListResponse(items=[ContractResponse(**c) for c in items])


@router.post(
    "/infer/{agent_id}",
    status_code=status.HTTP_201_CREATED,
    response_model=ContractResponse,
)
async def infer_contract(
    agent_id: UUID,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> ContractResponse:
    service = ContractService(db)
    result = await service.infer_contract(user.org_id, agent_id)
    return ContractResponse(**result)


@router.get("/agent/{agent_id}/latest", response_model=ContractResponse)
async def get_latest_contract(
    agent_id: UUID,
    user: CurrentUser = require_scope("contract:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> ContractResponse:
    service = ContractService(db)
    result = await service.get_latest(user.org_id, agent_id)
    return ContractResponse(**result)


@router.get(
    "/agent/{agent_id}/versions",
    response_model=ContractListResponse,
)
async def list_contract_versions(
    agent_id: UUID,
    user: CurrentUser = require_scope("contract:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> ContractListResponse:
    service = ContractService(db)
    items = await service.list_versions(user.org_id, agent_id)
    return ContractListResponse(items=[ContractResponse(**c) for c in items])


@router.get("/{contract_id}", response_model=ContractResponse)
async def get_contract(
    contract_id: UUID,
    user: CurrentUser = require_scope("contract:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> ContractResponse:
    service = ContractService(db)
    result = await service.get_contract(user.org_id, contract_id)
    return ContractResponse(**result)


@router.put("/{contract_id}", response_model=ContractResponse)
async def update_contract(
    contract_id: UUID,
    payload: ContractUpdateRequest,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> ContractResponse:
    service = ContractService(db)
    result = await service.update_contract(
        user.org_id,
        contract_id,
        payload.yaml_content,
    )
    return ContractResponse(**result)


@router.post(
    "/{contract_id}/promote",
    response_model=ContractResponse,
)
async def promote_contract(
    contract_id: UUID,
    user: CurrentUser = require_minimum_role("OWNER"),
    db: AsyncSession = Depends(get_db),
) -> ContractResponse:
    service = ContractService(db)
    result = await service.promote_contract(user.org_id, contract_id)
    return ContractResponse(**result)


@router.get("/{contract_id}/diff", response_model=ContractDiffResponse)
async def diff_contract(
    contract_id: UUID,
    user: CurrentUser = require_scope("contract:read", "VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> ContractDiffResponse:
    service = ContractService(db)
    result = await service.diff_versions(user.org_id, contract_id)
    return ContractDiffResponse(**result)
