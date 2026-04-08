from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class TestCaseSource(str, enum.Enum):
    AUTO_FAILURE = "auto_failure"
    AUTO_ANOMALY = "auto_anomaly"
    MANUAL = "manual"
    PROACTIVE = "proactive"


class TestRunStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class TestResultStatus(str, enum.Enum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


class TestSuite(Base, TimestampMixin):
    __tablename__ = "test_suites"
    __table_args__ = (
        UniqueConstraint("org_id", "agent_id", "name", name="uq_test_suite_org_agent_name"),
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
    agent_id: Mapped[UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    config: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )


class TestCase(Base, TimestampMixin):
    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("suite_id", "source_trace_id", name="uq_test_case_suite_trace"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    suite_id: Mapped[UUID] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[TestCaseSource] = mapped_column(
        Enum(TestCaseSource),
        nullable=False,
        server_default="MANUAL",
    )
    source_trace_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        default="",
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    captured_state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    assertions: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    chaos_config: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )


class TestRun(Base, TimestampMixin):
    __tablename__ = "test_runs"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    suite_id: Mapped[UUID] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trigger: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="manual",
    )
    status: Mapped[TestRunStatus] = mapped_column(
        Enum(TestRunStatus),
        nullable=False,
        server_default="PENDING",
    )
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    results_summary: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )


class TestResult(Base, TimestampMixin):
    __tablename__ = "test_results"
    __table_args__ = (
        UniqueConstraint("run_id", "case_id", name="uq_test_result_run_case"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[TestResultStatus] = mapped_column(
        Enum(TestResultStatus),
        nullable=False,
        server_default="PASSED",
    )
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assertion_results: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    replay_log: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    error_message: Mapped[str] = mapped_column(
        Text,
        server_default="",
        nullable=False,
    )
