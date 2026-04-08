"""Published false-positive metric snapshots.

These are durable records of measured false-positive rates used by
the enforcement policy to decide whether block mode is safe.

This is a snapshot store, not the computation pipeline.
Snapshots are published externally (manual or future automation job)
and consumed by the enforcement policy evaluator.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class FalsePositiveMetricSnapshot(Base, TimestampMixin):
    """A published measurement of false-positive rate for a profile tier.

    Used by the enforcement policy to gate block-mode eligibility.
    Block mode requires a fresh, sufficient, low-FP-rate snapshot.
    """

    __tablename__ = "false_positive_metric_snapshots"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    profile_tier: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    policy_version: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    false_positive_rate: Mapped[float] = mapped_column(Float, nullable=False)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    window_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    metadata_extra: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
