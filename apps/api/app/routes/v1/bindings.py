"""Agent-repo binding management routes.

Bindings map Tracq agents to repository paths so the diff classifier
knows which file changes affect which agents.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.github_repo import GitHubRepository

router = APIRouter(prefix="/bindings", tags=["bindings"])


class InstallationResponse(BaseModel):
    id: UUID
    installation_id: int
    account_login: str
    account_type: str
    api_base_url: str
    status: str
    created_at: str


@router.get("/installations")
async def list_installations(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """List GitHub App installations for this org.

    Returns the internal installation UUIDs needed for creating bindings.
    """
    from sqlalchemy import select
    from app.models.github_installation import GitHubInstallation

    result = await db.execute(
        select(GitHubInstallation)
        .where(GitHubInstallation.org_id == user.org_id)
        .order_by(GitHubInstallation.created_at.desc())
    )
    installations = list(result.scalars().all())

    return {
        "items": [
            {
                "id": str(i.id),
                "installation_id": i.installation_id,
                "account_login": i.account_login,
                "account_type": i.account_type,
                "api_base_url": i.api_base_url,
                "status": i.status.value if hasattr(i.status, "value") else str(i.status),
                "created_at": i.created_at.isoformat() if i.created_at else "",
            }
            for i in installations
        ]
    }


class InstallationClaimRequest(BaseModel):
    installation_id: int = Field(description="The GitHub installation ID (from the GitHub App install page)")
    api_base_url: str = Field(default="https://api.github.com")


@router.post("/installations/claim", status_code=status.HTTP_200_OK)
async def claim_installation(
    payload: InstallationClaimRequest,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Claim a GitHub App installation for your org.

    After installing the Tracq GitHub App on your GitHub org/account,
    use this endpoint with the installation ID to link it to your
    Tracq organization.

    Trust level: deterministic bootstrap (knowledge-of-installation-ID).
    This is NOT GitHub-backed ownership verification. A future version
    will use GitHub App setup_url callbacks for verified linking.

    Atomic: first claim wins. Re-claim by same org is idempotent.
    Claim by different org is rejected (404).
    """
    repo = GitHubRepository(db)
    inst = await repo.claim_installation(
        installation_id=payload.installation_id,
        org_id=user.org_id,
        api_base_url=payload.api_base_url,
    )
    if not inst:
        raise NotFoundError(
            "GitHub installation",
            f"{payload.installation_id} (not found or already claimed by another org)",
        )

    return {
        "id": str(inst.id),
        "installation_id": inst.installation_id,
        "account_login": inst.account_login,
        "org_id": str(inst.org_id),
        "status": inst.status.value if hasattr(inst.status, "value") else str(inst.status),
        "message": "Installation claimed successfully",
    }


class BindingCreateRequest(BaseModel):
    agent_id: UUID
    installation_id: UUID
    repo_full_name: str = Field(min_length=3, max_length=255)
    default_branch: str = Field(default="main", max_length=255)
    prompt_paths: list[str] = Field(default_factory=list)
    tool_schema_paths: list[str] = Field(default_factory=list)
    contract_paths: list[str] = Field(default_factory=list)
    config_paths: list[str] = Field(default_factory=list)
    code_paths: list[str] = Field(default_factory=list)


class BindingResponse(BaseModel):
    id: UUID
    agent_id: UUID
    installation_id: UUID
    repo_full_name: str
    default_branch: str
    prompt_paths: list[str]
    tool_schema_paths: list[str]
    contract_paths: list[str]
    config_paths: list[str]
    code_paths: list[str]
    active: bool
    created_at: str


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_binding(
    payload: BindingCreateRequest,
    user: CurrentUser = require_minimum_role("ADMIN"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Create an agent-repo binding.

    Maps a Tracq agent to a repository and the file paths that
    define its behavior (prompts, tool schemas, contracts, configs, code).
    """
    repo = GitHubRepository(db)

    # Verify installation belongs to this org
    inst = await repo.get_installation(payload.installation_id, user.org_id)
    if not inst:
        raise NotFoundError("GitHub installation", str(payload.installation_id))

    # Verify agent belongs to this org
    from app.repositories.agent_repo import AgentRepository

    agent_repo = AgentRepository(db)
    agent = await agent_repo.get_by_id(payload.agent_id, user.org_id)
    if not agent:
        raise NotFoundError("Agent", str(payload.agent_id))

    binding = await repo.create_binding(
        org_id=user.org_id,
        agent_id=payload.agent_id,
        installation_id=payload.installation_id,
        repo_full_name=payload.repo_full_name,
        default_branch=payload.default_branch,
        prompt_paths=payload.prompt_paths,
        tool_schema_paths=payload.tool_schema_paths,
        contract_paths=payload.contract_paths,
        config_paths=payload.config_paths,
        code_paths=payload.code_paths,
    )

    return _binding_response(binding)


@router.get("/")
async def list_bindings(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    agent_id: UUID | None = None,
) -> dict[str, Any]:
    """List agent-repo bindings for this org."""
    repo = GitHubRepository(db)

    if agent_id:
        bindings = await repo.list_bindings_for_agent(user.org_id, agent_id)
    else:
        from sqlalchemy import select
        from app.models.github_installation import AgentRepoBinding

        result = await db.execute(
            select(AgentRepoBinding)
            .where(
                AgentRepoBinding.org_id == user.org_id,
                AgentRepoBinding.active.is_(True),
            )
            .order_by(AgentRepoBinding.created_at.desc())
        )
        bindings = list(result.scalars().all())

    return {"items": [_binding_response(b) for b in bindings]}


@router.get("/{binding_id}")
async def get_binding(
    binding_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = GitHubRepository(db)
    binding = await repo.get_binding(binding_id, user.org_id)
    if not binding:
        raise NotFoundError("Binding", str(binding_id))
    return _binding_response(binding)


def _binding_response(b: Any) -> dict[str, Any]:
    return {
        "id": str(b.id),
        "agent_id": str(b.agent_id),
        "installation_id": str(b.installation_id),
        "repo_full_name": b.repo_full_name,
        "default_branch": b.default_branch,
        "prompt_paths": b.prompt_paths,
        "tool_schema_paths": b.tool_schema_paths,
        "contract_paths": b.contract_paths,
        "config_paths": b.config_paths,
        "code_paths": b.code_paths,
        "active": b.active,
        "created_at": b.created_at.isoformat() if b.created_at else "",
    }
