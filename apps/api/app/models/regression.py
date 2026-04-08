from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class RegressionRegistry(Base, TimestampMixin):
    __tablename__ = "regression_registry"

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
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    version_before: Mapped[str] = mapped_column(
        String(255),
        server_default="",
        nullable=False,
    )
    version_after: Mapped[str] = mapped_column(
        String(255),
        server_default="",
        nullable=False,
    )
    behavior_change: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    example_trace_id: Mapped[str] = mapped_column(
        String(255),
        server_default="",
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        server_default="open",
        nullable=False,
    )
