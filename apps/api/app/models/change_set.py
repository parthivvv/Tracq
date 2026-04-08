"""ChangeSet and ChangeSetFile models.

A ChangeSet is an immutable record of what changed in a PR at a specific
head SHA. ChangeSetFile tracks individual changed files with their
classification categories and confidence.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class ChangeSetStatus(str, enum.Enum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    PLANNED = "planned"
    DECIDED = "decided"
    ERRORED = "errored"


class ChangeSet(Base, TimestampMixin):
    """An immutable record of a PR change at a specific head SHA.

    Created when a PR webhook arrives. Progresses through:
    received → classified → planned → decided (or errored).
    """

    __tablename__ = "change_sets"
    __table_args__ = (
        UniqueConstraint("org_id", "installation_id", "repo_full_name", "pr_number", "head_sha", name="uq_change_set_pr_sha"),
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
    installation_id: Mapped[UUID] = mapped_column(
        ForeignKey("github_installations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    repo_owner: Mapped[str] = mapped_column(String(255), nullable=False)
    repo_name: Mapped[str] = mapped_column(String(255), nullable=False)
    repo_full_name: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    pr_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    pr_title: Mapped[str] = mapped_column(String(1000), nullable=False, server_default="")
    pr_author: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    base_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    head_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[ChangeSetStatus] = mapped_column(
        Enum(
            ChangeSetStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="received",
    )
    # Classification summary — populated after diff classifier runs
    classification_summary: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    # Temporal workflow ID for tracking
    workflow_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default="",
    )
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class ChangeSetFile(Base, TimestampMixin):
    """A single changed file within a ChangeSet.

    Stores the file path, change type, and classification categories
    assigned by the diff classifier. Having this as a separate table
    enables per-file queries and explainability.
    """

    __tablename__ = "change_set_files"
    __table_args__ = (
        UniqueConstraint("change_set_id", "file_path", name="uq_change_set_file_path"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    change_set_id: Mapped[UUID] = mapped_column(
        ForeignKey("change_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    change_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="modified",
    )  # added, modified, removed, renamed
    patch_preview: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # Classification output
    categories: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # [{"category": "prompt_change", "confidence": 0.95, "reason": "..."}]
    matched_agent_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # UUIDs of agents this file affects
