"""Stage 4A: Enforcement foundation.

Adds:
- GateVerdict 'block' value
- GateLifecycle enum (open/final/overridden)
- CompatibilityTier enum (a/b/c/d/unknown)
- Enforcement metadata columns on gate_decisions
- false_positive_metric_snapshots table

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-04-02

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add 'block' to gateverdict enum
    op.execute("ALTER TYPE gateverdict ADD VALUE IF NOT EXISTS 'block'")

    # Create new enums
    op.execute("CREATE TYPE gatelifecycle AS ENUM ('open', 'final', 'overridden')")
    op.execute("CREATE TYPE compatibilitytier AS ENUM ('a', 'b', 'c', 'd', 'unknown')")

    # Add enforcement metadata columns to gate_decisions
    # All have safe defaults so existing Stage 3 rows remain valid.
    op.add_column(
        "gate_decisions",
        sa.Column(
            "lifecycle",
            sa.Enum("open", "final", "overridden", name="gatelifecycle", create_type=False),
            server_default="final",
            nullable=False,
        ),
    )
    op.add_column(
        "gate_decisions",
        sa.Column("block_eligible", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "gate_decisions",
        sa.Column(
            "compatibility_tier",
            sa.Enum("a", "b", "c", "d", "unknown", name="compatibilitytier", create_type=False),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "gate_decisions",
        sa.Column("policy_version", sa.String(100), server_default="", nullable=False),
    )
    op.add_column(
        "gate_decisions",
        sa.Column("replay_fidelity", sa.Float(), nullable=True),
    )
    op.add_column(
        "gate_decisions",
        sa.Column(
            "compatibility_snapshot",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "gate_decisions",
        sa.Column(
            "fp_metric_snapshot",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )

    # Create false_positive_metric_snapshots table
    op.create_table(
        "false_positive_metric_snapshots",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("profile_tier", sa.String(50), nullable=False),
        sa.Column("policy_version", sa.String(100), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("false_positive_rate", sa.Float(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("metadata_extra", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fp_metric_snapshots_org_id", "false_positive_metric_snapshots", ["org_id"])
    op.create_index("ix_fp_metric_snapshots_profile_tier", "false_positive_metric_snapshots", ["profile_tier"])


def downgrade() -> None:
    op.drop_index("ix_fp_metric_snapshots_profile_tier", table_name="false_positive_metric_snapshots")
    op.drop_index("ix_fp_metric_snapshots_org_id", table_name="false_positive_metric_snapshots")
    op.drop_table("false_positive_metric_snapshots")

    op.drop_column("gate_decisions", "fp_metric_snapshot")
    op.drop_column("gate_decisions", "compatibility_snapshot")
    op.drop_column("gate_decisions", "replay_fidelity")
    op.drop_column("gate_decisions", "policy_version")
    op.drop_column("gate_decisions", "compatibility_tier")
    op.drop_column("gate_decisions", "block_eligible")
    op.drop_column("gate_decisions", "lifecycle")

    op.execute("DROP TYPE IF EXISTS compatibilitytier")
    op.execute("DROP TYPE IF EXISTS gatelifecycle")
    # Note: cannot remove a single value from a Postgres enum;
    # 'block' remains in gateverdict but is unused in downgrade.
