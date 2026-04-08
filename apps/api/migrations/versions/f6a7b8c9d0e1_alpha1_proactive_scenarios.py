"""Alpha-1: Proactive scenario entities + PROACTIVE test case source.

Adds:
- proactive_scenario_batches table
- proactive_scenarios table
- scenariostatus enum
- PROACTIVE value to testcasesource enum

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-04-03

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add PROACTIVE to testcasesource enum
    op.execute("ALTER TYPE testcasesource ADD VALUE IF NOT EXISTS 'proactive'")

    # Create scenario status enum explicitly before table creation
    op.execute(
        "DO $$ BEGIN "
        "CREATE TYPE scenariostatus AS ENUM "
        "('generated', 'accepted', 'dismissed', 'materialized', 'run'); "
        "EXCEPTION WHEN duplicate_object THEN NULL; "
        "END $$"
    )

    # Create proactive_scenario_batches
    op.create_table(
        "proactive_scenario_batches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("change_set_id", sa.UUID(), nullable=True),
        sa.Column("generation_mode", sa.String(100), server_default="full", nullable=False),
        sa.Column("total_scenarios", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["change_set_id"], ["change_sets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_proactive_batches_org_id", "proactive_scenario_batches", ["org_id"])
    op.create_index("ix_proactive_batches_agent_id", "proactive_scenario_batches", ["agent_id"])

    # Create proactive_scenarios
    op.create_table(
        "proactive_scenarios",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("change_set_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("priority", sa.String(50), server_default="medium", nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column(
            "status",
            sa.Enum("generated", "accepted", "dismissed", "materialized", "run",
                    name="scenariostatus", create_type=False),
            server_default="generated", nullable=False,
        ),
        sa.Column("source_types", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("draft_case", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("baseline_trace_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("materialized_case_id", sa.UUID(), nullable=True),
        sa.Column("last_run_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["proactive_scenario_batches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["change_set_id"], ["change_sets.id"]),
        sa.ForeignKeyConstraint(["materialized_case_id"], ["test_cases.id"]),
        sa.ForeignKeyConstraint(["last_run_id"], ["test_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_proactive_scenarios_batch_id", "proactive_scenarios", ["batch_id"])
    op.create_index("ix_proactive_scenarios_org_id", "proactive_scenarios", ["org_id"])
    op.create_index("ix_proactive_scenarios_agent_id", "proactive_scenarios", ["agent_id"])


def downgrade() -> None:
    op.drop_index("ix_proactive_scenarios_agent_id")
    op.drop_index("ix_proactive_scenarios_org_id")
    op.drop_index("ix_proactive_scenarios_batch_id")
    op.drop_table("proactive_scenarios")

    op.drop_index("ix_proactive_batches_agent_id")
    op.drop_index("ix_proactive_batches_org_id")
    op.drop_table("proactive_scenario_batches")

    op.execute("DROP TYPE IF EXISTS scenariostatus")
