"""Issue, Cluster, and RemediationPlan models.

Issues are deterministically fingerprinted regression records.
Clusters group repeated similar issues. RemediationPlans suggest
concrete fixes. All are durable backend objects — UI comes later.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class IssueSeverity(str, enum.Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class IssueStatus(str, enum.Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATED = "mitigated"
    RESOLVED = "resolved"


class Issue(Base, TimestampMixin):
    """A deterministically fingerprinted regression or failure pattern.

    Repeated similar regressions upsert the same issue rather than
    creating duplicates. The fingerprint is computed from the failure
    signature (affected tool + fault type + agent).
    """

    __tablename__ = "issues"
    __table_args__ = (
        UniqueConstraint("org_id", "fingerprint", name="uq_issue_org_fingerprint"),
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
    fingerprint: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    severity: Mapped[IssueSeverity] = mapped_column(
        Enum(
            IssueSeverity,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="medium",
    )
    status: Mapped[IssueStatus] = mapped_column(
        Enum(
            IssueStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="open",
    )
    # Which agents are affected
    affected_agent_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    # References to related objects
    linked_change_set_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    linked_run_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    # Evidence summary for quick display
    evidence_summary: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    # Occurrence tracking
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    cluster_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("clusters.id"),
        nullable=True,
    )


class ClusterStatus(str, enum.Enum):
    FORMING = "forming"
    ACTIVE = "active"
    MERGED = "merged"
    RETIRED = "retired"


class Cluster(Base, TimestampMixin):
    """Groups repeated similar issues into a pattern.

    Uses a deterministic cluster fingerprint based on the shared
    failure characteristics of its member issues.
    """

    __tablename__ = "clusters"
    __table_args__ = (
        UniqueConstraint("org_id", "fingerprint", name="uq_cluster_org_fingerprint"),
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
    fingerprint: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[ClusterStatus] = mapped_column(
        Enum(
            ClusterStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="forming",
    )
    affected_agent_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )


class RemediationStatus(str, enum.Enum):
    DRAFT = "draft"
    ACCEPTED = "accepted"
    EXECUTED = "executed"
    VALIDATED = "validated"
    REJECTED = "rejected"


class RemediationPlan(Base, TimestampMixin):
    """Concrete remediation recommendations for an issue or cluster.

    Backend-only in Stage 3 — no autonomous fixer. Deterministic
    scaffolding for suggested fixes, test additions, and contract changes.
    """

    __tablename__ = "remediation_plans"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    issue_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"),
        nullable=True,
    )
    cluster_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("clusters.id", ondelete="CASCADE"),
        nullable=True,
    )
    status: Mapped[RemediationStatus] = mapped_column(
        Enum(
            RemediationStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="draft",
    )
    # Recommendations
    hypotheses: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # [{"hypothesis": "...", "evidence": "...", "confidence": 0.8}]
    suggested_test_additions: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # [{"suite_id": "...", "description": "...", "chaos_config": {...}}]
    suggested_contract_changes: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # [{"field": "tools.search.timeout_ms", "from": 5000, "to": 10000, "reason": "..."}]
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
