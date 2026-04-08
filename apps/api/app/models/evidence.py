"""EvidenceBundle model — immutable evidence records.

An EvidenceBundle is the canonical raw evidence for a production trace.
It is stored as an immutable JSON artifact in S3/MinIO with a Postgres
manifest row for querying and lineage.

Once created, an EvidenceBundle is never modified.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class EvidenceBundleStatus(str, enum.Enum):
    RECEIVED = "received"
    NORMALIZED = "normalized"
    PROJECTED = "projected"
    COMPILED = "compiled"


class EvidenceBundle(Base, TimestampMixin):
    """Immutable evidence record for a production trace.

    The actual evidence payload lives in S3. This row is the
    manifest: metadata, location, integrity hash, and lifecycle status.
    """

    __tablename__ = "evidence_bundles"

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
    trace_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    status: Mapped[EvidenceBundleStatus] = mapped_column(
        Enum(
            EvidenceBundleStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="received",
    )
    s3_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manifest: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
