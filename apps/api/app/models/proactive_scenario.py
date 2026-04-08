"""Proactive scenario models.

A ProactiveScenarioBatch is a generation run that produces multiple
ProactiveScenario records. Each scenario is evidence-backed, executable,
and materializable into the existing test system.

Scenarios are NOT vague ideas. Each has:
- a human-readable title and rationale
- concrete evidence references
- a draft test case recipe
- a priority/risk score
- a lifecycle status
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, Float, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class ScenarioStatus(str, enum.Enum):
    GENERATED = "generated"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"
    MATERIALIZED = "materialized"
    RUN = "run"


class ProactiveScenarioBatch(Base, TimestampMixin):
    """A generation run that produces proactive scenarios for an agent."""

    __tablename__ = "proactive_scenario_batches"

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
    change_set_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("change_sets.id"),
        nullable=True,
    )
    generation_mode: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        server_default="full",
    )
    total_scenarios: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class ProactiveScenario(Base, TimestampMixin):
    """A single evidence-backed proactive test scenario."""

    __tablename__ = "proactive_scenarios"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    batch_id: Mapped[UUID] = mapped_column(
        ForeignKey("proactive_scenario_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
    change_set_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("change_sets.id"),
        nullable=True,
    )

    # --- Human-facing ---
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    priority: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="medium",
    )  # "critical", "high", "medium", "low"
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)

    # --- Lifecycle ---
    status: Mapped[ScenarioStatus] = mapped_column(
        Enum(
            ScenarioStatus,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="generated",
    )

    # --- Evidence ---
    source_types: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )  # ["fault_taxonomy", "issue_history", "coverage_gap", ...]
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence_refs: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )  # {"traces": [...], "issues": [...], "faults": [...], ...}

    # --- Draft test case recipe ---
    draft_case: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )  # shaped for materialization into TestCase

    # --- Comparison anchors ---
    baseline_trace_ids: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # --- Materialization / execution links ---
    materialized_case_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("test_cases.id"),
        nullable=True,
    )
    last_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("test_runs.id"),
        nullable=True,
    )
