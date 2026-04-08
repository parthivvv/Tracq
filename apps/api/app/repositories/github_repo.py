"""Repository for GitHub installations and agent-repo bindings."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.github_installation import AgentRepoBinding, GitHubInstallation, InstallationStatus


class GitHubRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # --- Installations ---

    async def upsert_installation(
        self,
        installation_id: int,
        account_login: str,
        account_type: str = "Organization",
        api_base_url: str = "https://api.github.com",
        org_id: UUID | None = None,
    ) -> GitHubInstallation:
        """Upsert a GitHub installation. org_id can be None (unclaimed)."""
        existing = await self.get_installation_by_github_id(installation_id, api_base_url)
        if existing:
            existing.status = InstallationStatus.ACTIVE
            existing.account_login = account_login
            if org_id:
                existing.org_id = org_id
            await self.db.flush()
            return existing

        inst = GitHubInstallation(
            org_id=org_id,
            installation_id=installation_id,
            account_login=account_login,
            account_type=account_type,
            api_base_url=api_base_url,
        )
        self.db.add(inst)
        await self.db.flush()
        return inst

    async def claim_installation(
        self,
        installation_id: int,
        org_id: UUID,
        api_base_url: str = "https://api.github.com",
    ) -> GitHubInstallation | None:
        """Atomically claim an unclaimed installation for an org.

        Uses UPDATE WHERE org_id IS NULL OR org_id = :org_id to avoid
        SELECT→SET race conditions. Returns None if:
        - installation not found
        - already claimed by a different org

        Idempotent: re-claiming by the same org succeeds as a no-op.
        """
        from sqlalchemy import update

        # Atomic: only claims if ACTIVE and unclaimed or already owned by this org.
        # Suspended/removed installations cannot be claimed.
        stmt = (
            update(GitHubInstallation)
            .where(
                GitHubInstallation.installation_id == installation_id,
                GitHubInstallation.api_base_url == api_base_url,
                GitHubInstallation.status == InstallationStatus.ACTIVE,
                (GitHubInstallation.org_id.is_(None) | (GitHubInstallation.org_id == org_id)),
            )
            .values(org_id=org_id)
            .returning(GitHubInstallation.id)
        )
        result = await self.db.execute(stmt)
        row = result.one_or_none()
        await self.db.flush()

        if not row:
            # Either not found or claimed by another org
            return None

        return await self.db.get(GitHubInstallation, row.id)

    async def get_installation_by_github_id(
        self,
        installation_id: int,
        api_base_url: str = "https://api.github.com",
    ) -> GitHubInstallation | None:
        result = await self.db.execute(
            select(GitHubInstallation).where(
                GitHubInstallation.installation_id == installation_id,
                GitHubInstallation.api_base_url == api_base_url,
            )
        )
        return result.scalar_one_or_none()

    async def get_installation(self, installation_uuid: UUID, org_id: UUID) -> GitHubInstallation | None:
        """Get an installation by UUID, scoped to org. Only returns ACTIVE installations."""
        result = await self.db.execute(
            select(GitHubInstallation).where(
                GitHubInstallation.id == installation_uuid,
                GitHubInstallation.org_id == org_id,
                GitHubInstallation.status == InstallationStatus.ACTIVE,
            )
        )
        return result.scalar_one_or_none()

    async def suspend_installation(
        self,
        installation_id: int,
        api_base_url: str = "https://api.github.com",
    ) -> None:
        inst = await self.get_installation_by_github_id(installation_id, api_base_url)
        if inst:
            inst.status = InstallationStatus.SUSPENDED
            await self.db.flush()

    async def remove_installation(
        self,
        installation_id: int,
        api_base_url: str = "https://api.github.com",
    ) -> None:
        inst = await self.get_installation_by_github_id(installation_id, api_base_url)
        if inst:
            inst.status = InstallationStatus.REMOVED
            await self.db.flush()

    # --- Agent-Repo Bindings ---

    async def create_binding(
        self,
        org_id: UUID,
        agent_id: UUID,
        installation_id: UUID,
        repo_full_name: str,
        default_branch: str = "main",
        prompt_paths: list[str] | None = None,
        tool_schema_paths: list[str] | None = None,
        contract_paths: list[str] | None = None,
        config_paths: list[str] | None = None,
        code_paths: list[str] | None = None,
    ) -> AgentRepoBinding:
        binding = AgentRepoBinding(
            org_id=org_id,
            agent_id=agent_id,
            installation_id=installation_id,
            repo_full_name=repo_full_name,
            default_branch=default_branch,
            prompt_paths=prompt_paths or [],
            tool_schema_paths=tool_schema_paths or [],
            contract_paths=contract_paths or [],
            config_paths=config_paths or [],
            code_paths=code_paths or [],
        )
        self.db.add(binding)
        await self.db.flush()
        return binding

    async def list_bindings_for_repo(
        self,
        org_id: UUID,
        installation_id: UUID,
        repo_full_name: str,
    ) -> list[AgentRepoBinding]:
        result = await self.db.execute(
            select(AgentRepoBinding).where(
                AgentRepoBinding.org_id == org_id,
                AgentRepoBinding.installation_id == installation_id,
                AgentRepoBinding.repo_full_name == repo_full_name,
                AgentRepoBinding.active.is_(True),
            )
        )
        return list(result.scalars().all())

    async def list_bindings_for_agent(
        self,
        org_id: UUID,
        agent_id: UUID,
    ) -> list[AgentRepoBinding]:
        result = await self.db.execute(
            select(AgentRepoBinding).where(
                AgentRepoBinding.org_id == org_id,
                AgentRepoBinding.agent_id == agent_id,
                AgentRepoBinding.active.is_(True),
            )
        )
        return list(result.scalars().all())

    async def get_binding(self, binding_id: UUID, org_id: UUID) -> AgentRepoBinding | None:
        result = await self.db.execute(
            select(AgentRepoBinding).where(
                AgentRepoBinding.id == binding_id,
                AgentRepoBinding.org_id == org_id,
            )
        )
        return result.scalar_one_or_none()
