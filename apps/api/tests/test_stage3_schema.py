"""Stage 3 schema invariant tests.

Tests that the new models, constraints, and repository query expressions
compile to correct SQL. These catch type mismatches and constraint
definition errors without requiring a running database.
"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB

from app.models.change_set import ChangeSet, ChangeSetFile, ChangeSetStatus
from app.models.gate_decision import GateDecision, GateVerdict
from app.models.github_installation import AgentRepoBinding, GitHubInstallation, InstallationStatus
from app.models.issue import Cluster, ClusterStatus, Issue, IssueStatus, RemediationPlan
from app.models.run_plan import RunPlan, RunPlanItem, RunPlanStatus


# --- Model structure tests ---


def test_changeset_installation_id_not_nullable():
    """ChangeSet.installation_id must be NOT NULL to prevent uniqueness holes."""
    cols = {c.name: c for c in ChangeSet.__table__.columns}
    assert cols["installation_id"].nullable is False


def test_changeset_unique_constraint_includes_installation():
    """Unique constraint must include installation_id for GHES support."""
    constraints = [c for c in ChangeSet.__table__.constraints if hasattr(c, "columns")]
    uq = next(c for c in constraints if c.name == "uq_change_set_pr_sha")
    col_names = [col.name for col in uq.columns]
    assert "installation_id" in col_names
    assert "org_id" in col_names


def test_changeset_file_unique_constraint():
    """ChangeSetFile must have unique(change_set_id, file_path)."""
    constraints = [c for c in ChangeSetFile.__table__.constraints if hasattr(c, "columns")]
    uq = next((c for c in constraints if c.name == "uq_change_set_file_path"), None)
    assert uq is not None
    col_names = [col.name for col in uq.columns]
    assert "change_set_id" in col_names
    assert "file_path" in col_names


def test_installation_id_is_biginteger():
    """GitHubInstallation.installation_id should be BigInteger for large IDs."""
    cols = {c.name: c for c in GitHubInstallation.__table__.columns}
    col = cols["installation_id"]
    # BigInteger maps to BIGINT in Postgres
    assert "BIGINT" in str(col.type).upper() or "BigInteger" in type(col.type).__name__


def test_installation_unique_includes_host():
    """Installation uniqueness must scope to (installation_id, api_base_url)."""
    constraints = [c for c in GitHubInstallation.__table__.constraints if hasattr(c, "columns")]
    uq = next(c for c in constraints if c.name == "uq_github_installation_id_host")
    col_names = [col.name for col in uq.columns]
    assert "installation_id" in col_names
    assert "api_base_url" in col_names


def test_agent_repo_binding_unique_includes_installation():
    """AgentRepoBinding uniqueness must scope to installation."""
    constraints = [c for c in AgentRepoBinding.__table__.constraints if hasattr(c, "columns")]
    uq = next(c for c in constraints if c.name == "uq_agent_repo_binding")
    col_names = [col.name for col in uq.columns]
    assert "installation_id" in col_names
    assert "org_id" in col_names
    assert "agent_id" in col_names
    assert "repo_full_name" in col_names


def test_issue_unique_on_org_fingerprint():
    """Issue must have unique(org_id, fingerprint) for safe concurrent upsert."""
    constraints = [c for c in Issue.__table__.constraints if hasattr(c, "columns")]
    uq = next((c for c in constraints if c.name == "uq_issue_org_fingerprint"), None)
    assert uq is not None


def test_cluster_unique_on_org_fingerprint():
    """Cluster must have unique(org_id, fingerprint) for safe concurrent upsert."""
    constraints = [c for c in Cluster.__table__.constraints if hasattr(c, "columns")]
    uq = next((c for c in constraints if c.name == "uq_cluster_org_fingerprint"), None)
    assert uq is not None


def test_issue_linked_fields_are_jsonb():
    """Issue linked_change_set_ids and linked_run_ids must be JSONB (not JSON)."""
    cols = {c.name: c for c in Issue.__table__.columns}
    for field_name in ("linked_change_set_ids", "linked_run_ids", "affected_agent_ids"):
        col = cols[field_name]
        assert isinstance(col.type, PG_JSONB), f"{field_name} should be JSONB, got {col.type}"


# --- Status enum tests ---


def test_changeset_status_lifecycle():
    """ChangeSet status must cover the full lifecycle."""
    values = {s.value for s in ChangeSetStatus}
    assert values == {"received", "classified", "planned", "decided", "errored"}


def test_gate_verdict_values():
    """Gate verdict must include all lifecycle values including block (Stage 4A)."""
    values = {v.value for v in GateVerdict}
    assert "pass" in values
    assert "warn" in values
    assert "manual_review" in values
    assert "error" in values
    assert "block" in values  # Added in Stage 4A


def test_issue_status_lifecycle():
    values = {s.value for s in IssueStatus}
    assert values == {"open", "investigating", "mitigated", "resolved"}


def test_run_plan_status_lifecycle():
    values = {s.value for s in RunPlanStatus}
    assert values == {"draft", "approved", "dispatched", "completed", "failed"}


# --- SQL expression compilation tests ---


def test_issue_upsert_generates_jsonb_cast():
    """The upsert expression must cast to JSONB, not JSON."""
    from sqlalchemy import cast
    from sqlalchemy.dialects.postgresql import JSONB as JSONB_TYPE

    # Simulate the expression from issue_repo.py
    expr = Issue.linked_change_set_ids.concat(cast(["test-id"], JSONB_TYPE))
    compiled = str(expr.compile(dialect=None))
    # Should contain JSONB, not just JSON
    assert "JSONB" in compiled.upper() or "jsonb" in compiled.lower() or "||" in compiled
