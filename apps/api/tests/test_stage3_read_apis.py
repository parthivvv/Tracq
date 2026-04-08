"""Stage 3 read API tests.

Tests the actual HTTP routes using TestClient with dependency overrides.
Verifies: 404 for missing IDs, response structure, limit validation.

Uses a single TestClient per class to avoid asyncpg connection pool
issues with rapid TestClient creation/destruction.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.dependencies import CurrentUser, get_current_user
from app.main import app


@pytest.fixture(autouse=True)
def _auth_override():
    """Set up VIEWER auth for all tests, clean up after."""
    user = CurrentUser(user_id=uuid4(), org_id=uuid4(), role="VIEWER")

    async def _override():
        return user

    app.dependency_overrides[get_current_user] = _override
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    """Single TestClient instance per test."""
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class TestChangeSets:
    def test_get_404(self, client):
        resp = client.get(f"/api/v1/change-sets/{uuid4()}")
        assert resp.status_code == 404

    def test_list_returns_200(self, client):
        resp = client.get("/api/v1/change-sets")
        assert resp.status_code == 200
        assert "items" in resp.json()


class TestGateDecisions:
    def test_list_returns_200(self, client):
        resp = client.get("/api/v1/gate-decisions")
        assert resp.status_code == 200
        assert "items" in resp.json()

    def test_get_404(self, client):
        resp = client.get(f"/api/v1/gate-decisions/{uuid4()}")
        assert resp.status_code == 404


class TestIssues:
    def test_list_returns_200(self, client):
        resp = client.get("/api/v1/issues")
        assert resp.status_code == 200
        assert "items" in resp.json()

    def test_get_404(self, client):
        resp = client.get(f"/api/v1/issues/{uuid4()}")
        assert resp.status_code == 404


class TestClusters:
    def test_list_returns_200(self, client):
        resp = client.get("/api/v1/clusters")
        assert resp.status_code == 200
        assert "items" in resp.json()

    def test_get_404(self, client):
        resp = client.get(f"/api/v1/clusters/{uuid4()}")
        assert resp.status_code == 404


class TestRunPlans:
    def test_get_404(self, client):
        resp = client.get(f"/api/v1/run-plans/{uuid4()}")
        assert resp.status_code == 404


class TestGateDecisionResponseContract:
    """Verify the response shape of _gd_response includes all Stage 4A fields."""

    def test_response_includes_enforcement_fields(self):
        """The gate decision response serializer includes all new enforcement fields."""
        from unittest.mock import MagicMock

        from app.models.gate_decision import CompatibilityTier, GateLifecycle, GateVerdict
        from app.routes.v1.gate_decisions import _gd_response

        gd = MagicMock()
        gd.id = uuid4()
        gd.org_id = uuid4()
        gd.change_set_id = uuid4()
        gd.run_plan_id = uuid4()
        gd.decision = GateVerdict.WARN
        gd.confidence = 0.75
        gd.rationale = "test"
        gd.contract_impact = {}
        gd.regression_summary = {}
        gd.economic_impact = {}
        gd.check_run_id = 123
        gd.check_run_status = "neutral"
        gd.created_at = None
        gd.report_markdown = "# Report"
        # Stage 4A fields
        gd.lifecycle = GateLifecycle.FINAL
        gd.block_eligible = False
        gd.compatibility_tier = CompatibilityTier.UNKNOWN
        gd.policy_version = "4a-v1"
        gd.replay_fidelity = None
        gd.compatibility_snapshot = {}
        gd.fp_metric_snapshot = {}

        resp = _gd_response(gd, include_report=True)

        # Stage 3 fields still present
        assert "decision" in resp
        assert "confidence" in resp
        assert "rationale" in resp
        assert "contract_impact" in resp
        assert "regression_summary" in resp
        assert "economic_impact" in resp
        assert "check_run_id" in resp

        # Stage 4A enforcement fields present
        assert resp["lifecycle"] == "final"
        assert resp["block_eligible"] is False
        assert resp["compatibility_tier"] == "unknown"
        assert resp["policy_version"] == "4a-v1"
        assert resp["replay_fidelity"] is None
        assert resp["compatibility_snapshot"] == {}
        assert resp["fp_metric_snapshot"] == {}

        # Report included when requested
        assert resp["report_markdown"] == "# Report"

    def test_response_without_report(self):
        """List response omits report_markdown."""
        from unittest.mock import MagicMock

        from app.models.gate_decision import CompatibilityTier, GateLifecycle, GateVerdict
        from app.routes.v1.gate_decisions import _gd_response

        gd = MagicMock()
        gd.id = uuid4()
        gd.org_id = uuid4()
        gd.change_set_id = uuid4()
        gd.run_plan_id = None
        gd.decision = GateVerdict.PASS
        gd.confidence = 0.9
        gd.rationale = ""
        gd.contract_impact = {}
        gd.regression_summary = {}
        gd.economic_impact = {}
        gd.check_run_id = None
        gd.check_run_status = ""
        gd.created_at = None
        gd.lifecycle = GateLifecycle.FINAL
        gd.block_eligible = False
        gd.compatibility_tier = CompatibilityTier.A
        gd.policy_version = ""
        gd.replay_fidelity = 0.99
        gd.compatibility_snapshot = {"tier": "a"}
        gd.fp_metric_snapshot = {"fp_rate": 0.005}

        resp = _gd_response(gd, include_report=False)
        assert "report_markdown" not in resp
        assert resp["compatibility_tier"] == "a"
        assert resp["replay_fidelity"] == 0.99


class TestListLimits:
    def test_limit_over_100_rejected(self, client):
        resp = client.get("/api/v1/change-sets?limit=101")
        assert resp.status_code == 422

    def test_limit_zero_rejected(self, client):
        resp = client.get("/api/v1/issues?limit=0")
        assert resp.status_code == 422
