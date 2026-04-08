"""GitHub App installation and agent-to-repo binding models.

GitHubInstallation tracks where the Tracq GitHub App is installed.
AgentRepoBinding maps Tracq agents to repository paths so the diff
classifier knows which changes affect which agents.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, Enum, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class InstallationStatus(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REMOVED = "removed"


class GitHubInstallation(Base, TimestampMixin):
    """A GitHub App installation on an org/user account.

    Installations start as unclaimed (org_id=NULL) when the webhook
    arrives. A user then claims the installation via POST /bindings/installations/claim,
    which links it to their org. This avoids heuristic slug matching.

    Uniqueness is scoped to (installation_id, api_base_url) for GHES support.
    """

    __tablename__ = "github_installations"
    __table_args__ = (
        UniqueConstraint(
            "installation_id", "api_base_url",
            name="uq_github_installation_id_host",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    org_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    installation_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    account_login: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="Organization",
    )
    api_base_url: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        server_default="https://api.github.com",
    )
    status: Mapped[InstallationStatus] = mapped_column(
        Enum(
            InstallationStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="active",
    )


class AgentRepoBinding(Base, TimestampMixin):
    """Maps a Tracq agent to a repository and the file paths that define it.

    The diff classifier uses these bindings to determine which agents
    are affected by a PR. Path globs specify where prompts, tool schemas,
    contracts, and agent configs live in the repo.
    """

    __tablename__ = "agent_repo_bindings"
    __table_args__ = (
        UniqueConstraint(
            "org_id", "agent_id", "installation_id", "repo_full_name",
            name="uq_agent_repo_binding",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    installation_id: Mapped[UUID] = mapped_column(
        ForeignKey("github_installations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    repo_full_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    default_branch: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default="main",
    )
    # Path globs for agent-relevant files
    prompt_paths: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        server_default=text("'{}'::text[]"),
        nullable=False,
    )
    tool_schema_paths: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        server_default=text("'{}'::text[]"),
        nullable=False,
    )
    contract_paths: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        server_default=text("'{}'::text[]"),
        nullable=False,
    )
    config_paths: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        server_default=text("'{}'::text[]"),
        nullable=False,
    )
    code_paths: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        server_default=text("'{}'::text[]"),
        nullable=False,
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
