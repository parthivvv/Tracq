"""Add trust kernel tables (evidence_bundles, replay_artifacts, verifier_results)
and unique constraint on test_results.

Revision ID: a1b2c3d4e5f6
Revises: 41bb68f9c84d
Create Date: 2026-04-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "41bb68f9c84d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Evidence bundles — immutable evidence records in S3
    op.create_table(
        "evidence_bundles",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("trace_id", sa.String(255), nullable=False),
        sa.Column(
            "status",
            sa.Enum("received", "normalized", "projected", "compiled", name="evidencebundlestatus"),
            server_default="received",
            nullable=False,
        ),
        sa.Column("s3_key", sa.String(1024), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manifest", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_bundles_org_id", "evidence_bundles", ["org_id"])
    op.create_index("ix_evidence_bundles_agent_id", "evidence_bundles", ["agent_id"])
    op.create_index("ix_evidence_bundles_trace_id", "evidence_bundles", ["trace_id"])

    # Replay artifacts — compiled replay bundles in S3
    op.create_table(
        "replay_artifacts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_bundle_id", sa.Uuid(), nullable=True),
        sa.Column("test_case_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "status",
            sa.Enum("compiled", "validated", "runnable", "deprecated", name="replayartifactstatus"),
            server_default="compiled",
            nullable=False,
        ),
        sa.Column("s3_key", sa.String(1024), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manifest", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_bundle_id"], ["evidence_bundles.id"]),
        sa.ForeignKeyConstraint(["test_case_id"], ["test_cases.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_replay_artifacts_org_id", "replay_artifacts", ["org_id"])
    op.create_index("ix_replay_artifacts_agent_id", "replay_artifacts", ["agent_id"])

    # Verifier results — per-verifier typed verdicts
    op.create_table(
        "verifier_results",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("verifier_name", sa.String(255), nullable=False),
        sa.Column("verifier_version", sa.String(50), server_default="1.0", nullable=False),
        sa.Column(
            "verdict",
            sa.Enum("pass", "fail", "warn", "error", "skip", name="verifierverdict"),
            nullable=False,
        ),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("severity", sa.String(50), server_default="error", nullable=False),
        sa.Column("detail", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["test_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["test_cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_verifier_results_run_id", "verifier_results", ["run_id"])

    # Unique constraint on test_results for idempotent upserts
    op.create_unique_constraint(
        "uq_test_result_run_case",
        "test_results",
        ["run_id", "case_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_test_result_run_case", "test_results", type_="unique")
    op.drop_table("verifier_results")
    op.drop_table("replay_artifacts")
    op.drop_table("evidence_bundles")
    op.execute("DROP TYPE IF EXISTS verifierverdict")
    op.execute("DROP TYPE IF EXISTS replayartifactstatus")
    op.execute("DROP TYPE IF EXISTS evidencebundlestatus")
