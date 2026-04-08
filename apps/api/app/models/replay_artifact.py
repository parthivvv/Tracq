"""ReplayArtifact model — compiled, versioned, immutable replay bundles.

A ReplayArtifact is a compiled test artifact containing everything needed
to faithfully replay an agent execution: message history, tool snapshots,
provider config, perturbation support, and expected outcomes.

Stored as an immutable JSON artifact in S3/MinIO with a Postgres manifest.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class ReplayArtifactStatus(str, enum.Enum):
    COMPILED = "compiled"
    VALIDATED = "validated"
    RUNNABLE = "runnable"
    DEPRECATED = "deprecated"


class ReplayArtifact(Base, TimestampMixin):
    """Compiled replay artifact for regression testing.

    The actual artifact payload lives in S3. This row is the manifest:
    metadata, location, integrity hash, compatibility profile, and lifecycle.
    """

    __tablename__ = "replay_artifacts"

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
    evidence_bundle_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("evidence_bundles.id"),
        nullable=True,
    )
    test_case_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("test_cases.id"),
        nullable=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[ReplayArtifactStatus] = mapped_column(
        Enum(
            ReplayArtifactStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="compiled",
    )
    s3_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manifest: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
