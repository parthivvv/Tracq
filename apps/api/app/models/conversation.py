"""Conversation testing data models.

A ConversationScenario describes WHAT to test: the agent, the persona,
the success criteria, and optional fault injection.

A ConversationRun is a single execution of a scenario: the actual
turn-by-turn conversation with verdicts and traces.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class ConversationRunStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class ConversationScenario(Base, TimestampMixin):
    """A reusable test scenario for multi-turn conversation testing."""

    __tablename__ = "conversation_scenarios"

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
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # How to reach the agent
    agent_endpoint: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        server_default="",
    )
    agent_headers: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )

    # Persona configuration
    persona_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        server_default="Default User",
    )
    persona_description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default="",
    )

    # Success criteria (user-defined)
    criteria: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # Auto-generated criteria from contract + World Model
    auto_criteria: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # Fault injection schedule: [{turn: int, tool_name: str, fault_type: str, parameters: dict}]
    fault_schedule: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # Configuration
    max_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    simulator_model: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        server_default="claude-sonnet-4-20250514",
    )


class ConversationRun(Base, TimestampMixin):
    """A single execution of a conversation scenario."""

    __tablename__ = "conversation_runs"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    scenario_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_scenarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[ConversationRunStatus] = mapped_column(
        Enum(ConversationRunStatus),
        nullable=False,
        server_default="PENDING",
    )

    # Turn-by-turn conversation log
    turns: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # Final evaluation
    final_verdict: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="",
    )
    final_reasoning: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default="",
    )

    # Per-criterion results
    criteria_results: Mapped[list] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )

    # Metrics
    total_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(
        nullable=False,
        default=0.0,
    )
    total_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
