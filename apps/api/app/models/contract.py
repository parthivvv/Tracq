from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class ContractStatus(str, enum.Enum):
    DRAFT = "draft"
    PROMOTED = "promoted"
    ENFORCED = "enforced"
    ARCHIVED = "archived"


class AgentContract(Base, TimestampMixin):
    __tablename__ = "agent_contracts"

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
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[ContractStatus] = mapped_column(
        Enum(ContractStatus),
        nullable=False,
        server_default="DRAFT",
    )
    yaml_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parsed: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    inferred_from_traces: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    parent_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_contracts.id"),
        nullable=True,
    )
    change_summary: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
        default="",
    )
