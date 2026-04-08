"""RunPlan and RunPlanItem models.

A RunPlan specifies which test suites, cases, and verifiers to execute
in response to a ChangeSet. Each item has an explicit selection reason.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, Float, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class RunPlanStatus(str, enum.Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    DISPATCHED = "dispatched"
    COMPLETED = "completed"
    FAILED = "failed"


class RunPlan(Base, TimestampMixin):
    """What should be tested and why, built from change intelligence.

    Links a ChangeSet to targeted test execution. Contains the full
    selection rationale so an engineer can understand why specific
    tests were chosen.
    """

    __tablename__ = "run_plans"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    change_set_id: Mapped[UUID] = mapped_column(
        ForeignKey("change_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mode: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="warn",
    )  # "warn" in this phase, "block" in Stage 4
    status: Mapped[RunPlanStatus] = mapped_column(
        Enum(
            RunPlanStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="draft",
    )
    # What the plan covers
    affected_agent_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    total_suites: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Confidence and blast radius
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    blast_radius: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="unknown",
    )  # "narrow", "medium", "broad", "unknown"
    # Overall rationale for the plan
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # Linked test run IDs (populated after dispatch)
    test_run_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    # Temporal workflow ID
    workflow_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default="",
    )


class RunPlanItem(Base, TimestampMixin):
    """A single item in a RunPlan — one suite or case to execute.

    Each item has an explicit selection reason so the engineer
    can understand why this specific test was chosen.
    """

    __tablename__ = "run_plan_items"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    run_plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("run_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # What to run
    suite_id: Mapped[UUID] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"),
        nullable=False,
    )
    case_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # Empty = run whole suite. Non-empty = run only these cases.
    # Why this was selected
    selection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    triggered_by_categories: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # ["prompt_change", "tool_schema_change"]
    priority: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="medium",
    )  # "high", "medium", "low"
    # Linked agent
    agent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agents.id"),
        nullable=True,
    )
