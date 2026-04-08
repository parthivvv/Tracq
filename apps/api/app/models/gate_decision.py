"""GateDecision model.

The authoritative merge decision for a PR change.

Stage 3 verdicts: pass, warn, manual_review, error.
Stage 4 adds: block (only when enforcement prerequisites are met).

Lifecycle tracks the decision's durability state:
- open: decision rendered, may still be subject to approval/override (Stage 4)
- final: decision is authoritative, no further changes expected
- overridden: an override has been applied (Stage 4 Checkpoint 6)

Enforcement metadata fields support the Stage 4A policy layer:
- compatibility_tier: the agent's compatibility classification
- block_eligible: whether block was structurally allowed
- policy_version: which enforcement policy version was applied
- replay_fidelity: measured replay fidelity at decision time (if available)
- compatibility_snapshot: full profile evaluation details (JSONB)
- fp_metric_snapshot: false-positive metric snapshot used (JSONB)
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Boolean, Enum, Float, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class GateVerdict(str, enum.Enum):
    PASS = "pass"
    WARN = "warn"
    MANUAL_REVIEW = "manual_review"
    BLOCK = "block"
    ERROR = "error"


class GateLifecycle(str, enum.Enum):
    OPEN = "open"
    FINAL = "final"
    OVERRIDDEN = "overridden"


class CompatibilityTier(str, enum.Enum):
    A = "a"
    B = "b"
    C = "c"
    D = "d"
    UNKNOWN = "unknown"


class GateDecision(Base, TimestampMixin):
    """The authoritative merge decision for a PR change.

    Links a ChangeSet + RunPlan to a final verdict with full
    explainability. The rendered report body is posted to
    the GitHub Check Run.
    """

    __tablename__ = "gate_decisions"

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
    run_plan_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("run_plans.id"),
        nullable=True,
    )

    # --- Core verdict ---
    decision: Mapped[GateVerdict] = mapped_column(
        Enum(
            GateVerdict,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # --- Lifecycle (Stage 4A) ---
    # Defaults to "final" because Stage 3 decisions are authoritative
    # immediately — there is no approval/override plane yet.
    # Checkpoint 6 will set "open" for block decisions that need approval.
    lifecycle: Mapped[GateLifecycle] = mapped_column(
        Enum(
            GateLifecycle,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="final",
    )

    # --- Enforcement metadata (Stage 4A) ---
    # All default conservatively so Stage 3-created decisions are safe.
    block_eligible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
    )
    compatibility_tier: Mapped[CompatibilityTier] = mapped_column(
        Enum(
            CompatibilityTier,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
        server_default="unknown",
    )
    policy_version: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        server_default="",
    )
    replay_fidelity: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    compatibility_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    fp_metric_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # --- Structured rationale ---
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    contract_impact: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    regression_summary: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    economic_impact: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # --- Report + GitHub Check ---
    report_markdown: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    check_run_id: Mapped[int | None] = mapped_column(nullable=True)
    check_run_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="",
    )
