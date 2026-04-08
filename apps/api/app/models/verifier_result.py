"""VerifierResult model — typed output from a single verifier.

Each verifier in the mesh produces an independent result with its own
verdict, confidence, severity, and detail. These are stored individually
so verdicts are auditable and independently reviewable.
"""

from __future__ import annotations

import enum
from uuid import UUID

from sqlalchemy import Enum, Float, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class VerifierVerdict(str, enum.Enum):
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    ERROR = "error"
    SKIP = "skip"


class VerifierResult(Base, TimestampMixin):
    """Result from a single verifier in the verdict mesh.

    Each test case execution produces one VerifierResult per verifier.
    The aggregate verdict comes from combining these independently.
    """

    __tablename__ = "verifier_results"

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
    verifier_name: Mapped[str] = mapped_column(String(255), nullable=False)
    verifier_version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="1.0",
    )
    verdict: Mapped[VerifierVerdict] = mapped_column(
        Enum(
            VerifierVerdict,
            values_callable=lambda cls: [e.value for e in cls],
        ),
        nullable=False,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    severity: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="error",
    )
    detail: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
