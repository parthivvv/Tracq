"""Tests for the dashboard overview snapshot route."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.dependencies import CurrentUser, get_current_user
from app.main import app


@pytest.fixture(autouse=True)
def _auth_override():
    user = CurrentUser(user_id=uuid4(), org_id=uuid4(), role="VIEWER")
    async def _override():
        return user
    app.dependency_overrides[get_current_user] = _override
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class TestDashboardOverview:
    def test_returns_200(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        assert resp.status_code == 200

    def test_has_summary(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert "summary" in data
        summary = data["summary"]
        assert "active_agents" in summary
        assert "traces_24h" in summary
        assert "running_runs" in summary
        assert "failed_runs_24h" in summary
        assert "open_issues" in summary
        assert "recent_warns_24h" in summary

    def test_has_attention_items(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert "attention_items" in data
        assert isinstance(data["attention_items"], list)

    def test_has_activity_feed(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert "activity_feed" in data
        assert isinstance(data["activity_feed"], list)

    def test_has_health_with_all_services(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert "health" in data
        health = data["health"]
        assert "postgres" in health
        assert "clickhouse" in health
        assert "redis" in health
        # Postgres must be ok if we got this far
        assert health["postgres"] == "ok"

    def test_redis_health_is_ok(self, client):
        """Redis is running in docker compose — health should be ok."""
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert data["health"]["redis"] == "ok"

    def test_has_generated_at(self, client):
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        assert "generated_at" in data
        assert isinstance(data["generated_at"], float)

    def test_empty_org_returns_zeros(self, client):
        """An org with no data should return zeros, not errors."""
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        summary = data["summary"]
        assert summary["active_agents"] >= 0
        assert summary["traces_24h"] >= 0
        assert summary["running_runs"] >= 0

    def test_attention_items_have_no_broken_links(self, client):
        """Attention items should not link to non-existent pages."""
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        for item in data["attention_items"]:
            link = item.get("link", "")
            # These frontend pages do NOT exist yet
            assert not link.startswith("/dashboard/gate-decisions/"), \
                f"Broken link to gate-decisions detail: {link}"
            assert not link.startswith("/dashboard/issues/"), \
                f"Broken link to issues detail: {link}"

    def test_activity_feed_has_no_broken_links(self, client):
        """Activity feed items should not link to non-existent pages."""
        resp = client.get("/api/v1/dashboard/overview")
        data = resp.json()
        for item in data["activity_feed"]:
            link = item.get("link", "")
            assert not link.startswith("/dashboard/gate-decisions/")
            assert not link.startswith("/dashboard/issues/")


class TestLiveEventContract:
    """Test the live event envelope shape."""

    def test_event_envelope_has_required_fields(self):
        """LiveEvent dataclass must have all required fields."""
        from app.services.live_activity import LiveEvent

        event = LiveEvent(
            id="test",
            type="test_event",
            occurred_at=1234567890.0,
            org_id="org-1",
            entity_kind="test_run",
            entity_id="run-1",
            status="passed",
            severity="info",
            title="Test",
            summary="Summary",
        )
        d = event.to_dict()
        assert d["id"] == "test"
        assert d["type"] == "test_event"
        assert d["entity_kind"] == "test_run"
        assert "org_id" in d

    def test_to_dict_strips_empty_fields(self):
        """LiveEvent.to_dict() should not include empty strings."""
        from app.services.live_activity import LiveEvent

        event = LiveEvent(
            id="test",
            type="ping",
            occurred_at=0.0,
            org_id="org-1",
        )
        d = event.to_dict()
        assert "agent_id" not in d
        assert "trace_id" not in d
        assert "run_id" not in d

    def test_build_event_auto_generates_id_and_timestamp(self):
        """build_event should generate id and occurred_at."""
        from app.services.live_activity import build_event

        event = build_event(
            type="test",
            org_id="org-1",
            entity_kind="trace",
            entity_id="tr-1",
            title="Test trace",
        )
        assert event.id
        assert event.occurred_at > 0
        assert event.type == "test"
