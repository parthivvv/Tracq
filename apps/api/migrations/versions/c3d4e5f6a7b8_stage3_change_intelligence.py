"""Stage 3: Change Intelligence entities.

Creates: github_installations, agent_repo_bindings, change_sets,
change_set_files, run_plans, run_plan_items, gate_decisions,
issues, clusters, remediation_plans.

Revision ID: c3d4e5f6a7b8
Revises: a1b2c3d4e5f6
Create Date: 2026-04-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b8"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- GitHub Installations ---
    op.create_table(
        "github_installations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=True),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("account_login", sa.String(255), nullable=False),
        sa.Column("account_type", sa.String(50), server_default="Organization", nullable=False),
        sa.Column("api_base_url", sa.String(512), server_default="https://api.github.com", nullable=False),
        sa.Column("status", sa.Enum("active", "suspended", "removed", name="installationstatus"), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("installation_id", "api_base_url", name="uq_github_installation_id_host"),
    )
    op.create_index("ix_github_installations_org_id", "github_installations", ["org_id"])

    # --- Agent-Repo Bindings ---
    op.create_table(
        "agent_repo_bindings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("installation_id", sa.Uuid(), nullable=False),
        sa.Column("repo_full_name", sa.String(255), nullable=False),
        sa.Column("default_branch", sa.String(255), server_default="main", nullable=False),
        sa.Column("prompt_paths", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("tool_schema_paths", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("contract_paths", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("config_paths", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("code_paths", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["installation_id"], ["github_installations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "agent_id", "installation_id", "repo_full_name", name="uq_agent_repo_binding"),
    )
    op.create_index("ix_agent_repo_bindings_org_id", "agent_repo_bindings", ["org_id"])
    op.create_index("ix_agent_repo_bindings_agent_id", "agent_repo_bindings", ["agent_id"])
    op.create_index("ix_agent_repo_bindings_repo", "agent_repo_bindings", ["repo_full_name"])

    # --- Clusters (before Issues, since Issues FK to Clusters) ---
    op.create_table(
        "clusters",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.Enum("forming", "active", "merged", "retired", name="clusterstatus"), server_default="forming", nullable=False),
        sa.Column("affected_agent_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("issue_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("summary", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "fingerprint", name="uq_cluster_org_fingerprint"),
    )
    op.create_index("ix_clusters_org_id", "clusters", ["org_id"])
    op.create_index("ix_clusters_fingerprint", "clusters", ["fingerprint"])

    # --- Change Sets ---
    op.create_table(
        "change_sets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("installation_id", sa.Uuid(), nullable=False),
        sa.Column("repo_owner", sa.String(255), nullable=False),
        sa.Column("repo_name", sa.String(255), nullable=False),
        sa.Column("repo_full_name", sa.String(512), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("pr_title", sa.String(1000), server_default="", nullable=False),
        sa.Column("pr_author", sa.String(255), server_default="", nullable=False),
        sa.Column("base_sha", sa.String(40), nullable=False),
        sa.Column("head_sha", sa.String(40), nullable=False),
        sa.Column("status", sa.Enum("received", "classified", "planned", "decided", "errored", name="changesetstatus"), server_default="received", nullable=False),
        sa.Column("classification_summary", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("workflow_id", sa.String(255), server_default="", nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["installation_id"], ["github_installations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "installation_id", "repo_full_name", "pr_number", "head_sha", name="uq_change_set_pr_sha"),
    )
    op.create_index("ix_change_sets_org_id", "change_sets", ["org_id"])
    op.create_index("ix_change_sets_repo", "change_sets", ["repo_full_name"])
    op.create_index("ix_change_sets_pr", "change_sets", ["pr_number"])

    # --- Change Set Files ---
    op.create_table(
        "change_set_files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        sa.Column("file_path", sa.String(1024), nullable=False),
        sa.Column("change_type", sa.String(50), server_default="modified", nullable=False),
        sa.Column("patch_preview", sa.Text(), server_default="", nullable=False),
        sa.Column("categories", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("matched_agent_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["change_set_id"], ["change_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("change_set_id", "file_path", name="uq_change_set_file_path"),
    )
    op.create_index("ix_change_set_files_cs_id", "change_set_files", ["change_set_id"])

    # --- Run Plans ---
    op.create_table(
        "run_plans",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(50), server_default="warn", nullable=False),
        sa.Column("status", sa.Enum("draft", "approved", "dispatched", "completed", "failed", name="runplanstatus"), server_default="draft", nullable=False),
        sa.Column("affected_agent_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("total_suites", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_cases", sa.Integer(), server_default="0", nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("blast_radius", sa.String(50), server_default="unknown", nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column("test_run_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("workflow_id", sa.String(255), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["change_set_id"], ["change_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_run_plans_org_id", "run_plans", ["org_id"])
    op.create_index("ix_run_plans_cs_id", "run_plans", ["change_set_id"])

    # --- Run Plan Items ---
    op.create_table(
        "run_plan_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_plan_id", sa.Uuid(), nullable=False),
        sa.Column("suite_id", sa.Uuid(), nullable=False),
        sa.Column("case_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("selection_reason", sa.Text(), nullable=False),
        sa.Column("triggered_by_categories", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("priority", sa.String(50), server_default="medium", nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["run_plan_id"], ["run_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["suite_id"], ["test_suites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_run_plan_items_plan_id", "run_plan_items", ["run_plan_id"])

    # --- Gate Decisions ---
    op.create_table(
        "gate_decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        sa.Column("run_plan_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.Enum("pass", "warn", "manual_review", "error", name="gateverdict"), nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column("contract_impact", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("regression_summary", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("economic_impact", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("report_markdown", sa.Text(), server_default="", nullable=False),
        sa.Column("check_run_id", sa.Integer(), nullable=True),
        sa.Column("check_run_status", sa.String(50), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["change_set_id"], ["change_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_plan_id"], ["run_plans.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gate_decisions_org_id", "gate_decisions", ["org_id"])
    op.create_index("ix_gate_decisions_cs_id", "gate_decisions", ["change_set_id"])

    # --- Issues ---
    op.create_table(
        "issues",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("severity", sa.Enum("critical", "high", "medium", "low", name="issueseverity"), server_default="medium", nullable=False),
        sa.Column("status", sa.Enum("open", "investigating", "mitigated", "resolved", name="issuestatus"), server_default="open", nullable=False),
        sa.Column("affected_agent_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("linked_change_set_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("linked_run_ids", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("evidence_summary", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("cluster_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cluster_id"], ["clusters.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "fingerprint", name="uq_issue_org_fingerprint"),
    )
    op.create_index("ix_issues_org_id", "issues", ["org_id"])
    op.create_index("ix_issues_fingerprint", "issues", ["fingerprint"])

    # --- Remediation Plans ---
    op.create_table(
        "remediation_plans",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("issue_id", sa.Uuid(), nullable=True),
        sa.Column("cluster_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Enum("draft", "accepted", "executed", "validated", "rejected", name="remediationstatus"), server_default="draft", nullable=False),
        sa.Column("hypotheses", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("suggested_test_additions", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("suggested_contract_changes", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cluster_id"], ["clusters.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_remediation_plans_org_id", "remediation_plans", ["org_id"])


def downgrade() -> None:
    op.drop_table("remediation_plans")
    op.drop_table("issues")
    op.drop_table("gate_decisions")
    op.drop_table("run_plan_items")
    op.drop_table("run_plans")
    op.drop_table("change_set_files")
    op.drop_table("change_sets")
    op.drop_table("clusters")
    op.drop_table("agent_repo_bindings")
    op.drop_table("github_installations")
    op.execute("DROP TYPE IF EXISTS remediationstatus")
    op.execute("DROP TYPE IF EXISTS issuestatus")
    op.execute("DROP TYPE IF EXISTS issueseverity")
    op.execute("DROP TYPE IF EXISTS clusterstatus")
    op.execute("DROP TYPE IF EXISTS gateverdict")
    op.execute("DROP TYPE IF EXISTS runplanstatus")
    op.execute("DROP TYPE IF EXISTS changesetstatus")
    op.execute("DROP TYPE IF EXISTS installationstatus")
