"""Webhook route integration tests.

Tests the actual /api/v1/github/webhooks endpoint using FastAPI TestClient.
Covers: flag disabled, valid signature, invalid signature, and delivery semantics.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.main import app


_TEST_SECRET = "test-webhook-secret"


def _make_pr_payload(
    installation_id: int = 12345,
    repo_full_name: str = "org/repo",
    pr_number: int = 1,
    head_sha: str = "abc123def456",
    action: str = "opened",
) -> dict:
    return {
        "action": action,
        "installation": {"id": installation_id},
        "repository": {
            "full_name": repo_full_name,
            "name": repo_full_name.split("/")[-1],
            "owner": {"login": repo_full_name.split("/")[0]},
        },
        "pull_request": {
            "number": pr_number,
            "title": "Test PR",
            "user": {"login": "testuser"},
            "base": {"sha": "base123"},
            "head": {"sha": head_sha},
        },
    }


def _sign(payload: bytes, secret: str) -> str:
    mac = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def _post_webhook(
    client: TestClient,
    payload: dict,
    secret: str = _TEST_SECRET,
    event_type: str = "pull_request",
) -> any:
    body = json.dumps(payload).encode()
    sig = _sign(body, secret)
    return client.post(
        "/api/v1/github/webhooks",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": sig,
            "X-GitHub-Event": event_type,
            "X-GitHub-Delivery": "test-delivery-123",
        },
    )


class TestWebhookFlagDisabled:
    """When ff_github_app=False, webhook returns disabled status."""

    def test_webhook_disabled_returns_accepted(self):
        """Disabled webhook returns 202 with disabled message."""
        # Default: ff_github_app=False
        client = TestClient(app, raise_server_exceptions=False)
        payload = _make_pr_payload()
        body = json.dumps(payload).encode()
        sig = _sign(body, _TEST_SECRET)
        resp = client.post(
            "/api/v1/github/webhooks",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": sig,
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": "test-1",
            },
        )
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "disabled"


class TestWebhookSignature:
    """Signature verification at the route level."""

    def test_invalid_signature_returns_401(self):
        """Wrong secret → 401."""
        import os

        # Enable the flag and set secret for this test
        os.environ["FF_GITHUB_APP"] = "true"
        os.environ["GITHUB_WEBHOOK_SECRET"] = _TEST_SECRET

        # Clear settings cache
        from app.config import get_settings
        get_settings.cache_clear()

        try:
            client = TestClient(app, raise_server_exceptions=False)
            payload = _make_pr_payload()
            body = json.dumps(payload).encode()
            wrong_sig = _sign(body, "wrong-secret")
            resp = client.post(
                "/api/v1/github/webhooks",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Hub-Signature-256": wrong_sig,
                    "X-GitHub-Event": "pull_request",
                    "X-GitHub-Delivery": "test-2",
                },
            )
            assert resp.status_code == 401
        finally:
            os.environ.pop("FF_GITHUB_APP", None)
            os.environ.pop("GITHUB_WEBHOOK_SECRET", None)
            get_settings.cache_clear()

    def test_valid_signature_pr_unknown_installation_returns_5xx(self):
        """Valid signature + PR event with unknown installation → 5xx retryable.

        When the installation doesn't exist (DB up but no row) → 503 (not_ready).
        When DB is down → 500 (failed). Either way, not 202.
        """
        import os

        os.environ["FF_GITHUB_APP"] = "true"
        os.environ["GITHUB_WEBHOOK_SECRET"] = _TEST_SECRET

        from app.config import get_settings
        get_settings.cache_clear()

        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = _post_webhook(client, _make_pr_payload())
            # Must be retryable: 500 (DB down) or 503 (installation not found)
            assert resp.status_code >= 500, (
                f"Expected 5xx retryable error, got {resp.status_code}"
            )
        finally:
            os.environ.pop("FF_GITHUB_APP", None)
            os.environ.pop("GITHUB_WEBHOOK_SECRET", None)
            get_settings.cache_clear()

    def test_non_pr_event_accepted(self):
        """Non-PR events are accepted and ignored."""
        import os

        os.environ["FF_GITHUB_APP"] = "true"
        os.environ["GITHUB_WEBHOOK_SECRET"] = _TEST_SECRET

        from app.config import get_settings
        get_settings.cache_clear()

        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = _post_webhook(
                client,
                {"action": "created"},
                event_type="installation",
            )
            assert resp.status_code == 202
            data = resp.json()
            assert data["event"] == "installation"
        finally:
            os.environ.pop("FF_GITHUB_APP", None)
            os.environ.pop("GITHUB_WEBHOOK_SECRET", None)
            get_settings.cache_clear()
