"""Tests for webhook Temporal workflow dispatch behavior.

Route-level tests that prove:
1. Temporal start failure → webhook returns 500 (not silent 202)
2. Duplicate workflow (redelivery) → webhook returns 202 (idempotent)
3. FF_CHANGE_INTELLIGENCE off → no dispatch even with FF_TEMPORAL_WORKFLOW on
4. suite_task_queue is propagated from settings

Uses TestClient against the real FastAPI app with narrowly-scoped
patches on the Temporal client boundary only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from app.main import app

_TEST_SECRET = "test-dispatch-secret"


def _sign(payload: bytes, secret: str) -> str:
    return f"sha256={hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()}"


def _make_pr_payload(installation_id: int = 55555) -> dict:
    return {
        "action": "opened",
        "installation": {"id": installation_id},
        "repository": {
            "full_name": "dispatch-org/repo",
            "name": "repo",
            "owner": {"login": "dispatch-org"},
        },
        "pull_request": {
            "number": 99,
            "title": "Test PR",
            "user": {"login": "testuser"},
            "base": {"sha": "aaa111"},
            "head": {"sha": "bbb222"},
        },
    }


def _post_webhook(client, payload, secret=_TEST_SECRET):
    body = json.dumps(payload).encode()
    return client.post(
        "/api/v1/github/webhooks",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign(body, secret),
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "test-delivery-dispatch",
        },
    )


def _enable_flags(*flags):
    for f in flags:
        os.environ[f] = "true"
    os.environ["GITHUB_WEBHOOK_SECRET"] = _TEST_SECRET
    from app.config import get_settings
    get_settings.cache_clear()


def _disable_flags():
    for key in ["FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE",
                "GITHUB_WEBHOOK_SECRET"]:
        os.environ.pop(key, None)
    from app.config import get_settings
    get_settings.cache_clear()


class TestTemporalStartFailureReturns500:
    """When Temporal workflow start fails, webhook MUST return 500."""

    def test_temporal_connect_failure_returns_500(self):
        """Temporal connection refused → 500 so GitHub retries."""
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE")
        try:
            # Mock _persist_change_set to return "created" without needing a DB
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-temporal-fail",
            })
            # Mock Temporal client to fail
            mock_temporal = AsyncMock(side_effect=ConnectionRefusedError("no temporal"))

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", mock_temporal):
                    client = TestClient(app, raise_server_exceptions=False)
                    resp = _post_webhook(client, _make_pr_payload())
                    assert resp.status_code == 500, (
                        f"Expected 500 on Temporal failure, got {resp.status_code}"
                    )
        finally:
            _disable_flags()

    def test_temporal_rpc_unavailable_returns_500(self):
        """Temporal RPC UNAVAILABLE → 500."""
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE")
        try:
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-rpc-fail",
            })
            mock_client = AsyncMock()
            mock_client.start_workflow = AsyncMock(
                side_effect=RPCError(
                    message="unavailable",
                    status=RPCStatusCode.UNAVAILABLE,
                    raw_grpc_status=None,
                ),
            )
            mock_temporal = AsyncMock(return_value=mock_client)

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", mock_temporal):
                    client = TestClient(app, raise_server_exceptions=False)
                    resp = _post_webhook(client, _make_pr_payload())
                    assert resp.status_code == 500
        finally:
            _disable_flags()


class TestRedeliveryReturns202:
    """When workflow is already started (duplicate), webhook returns 202."""

    def test_workflow_already_started_error_returns_202(self):
        """WorkflowAlreadyStartedError (typed exception) → 202.

        This is the primary duplicate path: the temporalio client converts
        ALREADY_EXISTS gRPC status into WorkflowAlreadyStartedError when
        details are present.
        """
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE")
        try:
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-dup-typed",
            })
            mock_client = AsyncMock()
            mock_client.start_workflow = AsyncMock(
                side_effect=WorkflowAlreadyStartedError(
                    "wf-1", "ChangeIntelligenceWorkflow",
                ),
            )
            mock_temporal = AsyncMock(return_value=mock_client)

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", mock_temporal):
                    client = TestClient(app, raise_server_exceptions=False)
                    resp = _post_webhook(client, _make_pr_payload())
                    assert resp.status_code == 202, (
                        f"Expected 202 on WorkflowAlreadyStartedError, got {resp.status_code}"
                    )
        finally:
            _disable_flags()

    def test_rpc_already_exists_returns_202(self):
        """RPCError with ALREADY_EXISTS (raw fallback) → 202.

        Fallback path: if the gRPC details don't trigger typed conversion,
        the raw RPCError with ALREADY_EXISTS status is still idempotent.
        """
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE")
        try:
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-dup-rpc",
            })
            mock_client = AsyncMock()
            mock_client.start_workflow = AsyncMock(
                side_effect=RPCError(
                    message="already started",
                    status=RPCStatusCode.ALREADY_EXISTS,
                    raw_grpc_status=None,
                ),
            )
            mock_temporal = AsyncMock(return_value=mock_client)

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", mock_temporal):
                    client = TestClient(app, raise_server_exceptions=False)
                    resp = _post_webhook(client, _make_pr_payload())
                    assert resp.status_code == 202, (
                        f"Expected 202 on RPCError ALREADY_EXISTS, got {resp.status_code}"
                    )
        finally:
            _disable_flags()


class TestFeatureFlagGating:
    """Temporal dispatch requires BOTH FF_TEMPORAL_WORKFLOW and FF_CHANGE_INTELLIGENCE."""

    def test_temporal_flag_alone_does_not_dispatch(self):
        """FF_TEMPORAL_WORKFLOW=true but FF_CHANGE_INTELLIGENCE=false → no Temporal dispatch.

        The ChangeSet stays in RECEIVED — no classification, no workflow.
        Webhook returns 202 because persistence succeeded.
        """
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW")
        # FF_CHANGE_INTELLIGENCE is NOT set
        try:
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-no-ci",
            })
            temporal_called = {"called": False}

            async def _spy_temporal():
                temporal_called["called"] = True
                return AsyncMock()

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", _spy_temporal):
                    client = TestClient(app, raise_server_exceptions=False)
                    resp = _post_webhook(client, _make_pr_payload())
                    assert resp.status_code == 202
                    assert not temporal_called["called"], (
                        "Temporal should NOT be called when FF_CHANGE_INTELLIGENCE is off"
                    )
        finally:
            _disable_flags()


class TestSuiteQueuePropagation:
    """suite_task_queue in ChangeIntelligenceInput must come from settings."""

    def test_suite_queue_matches_settings(self):
        """Verify the input passed to start_workflow has the correct suite queue."""
        _enable_flags("FF_GITHUB_APP", "FF_TEMPORAL_WORKFLOW", "FF_CHANGE_INTELLIGENCE")
        try:
            mock_persist = AsyncMock(return_value={
                "outcome": "created",
                "change_set_id": "cs-queue-test",
            })
            captured = {}

            mock_client = AsyncMock()

            async def _capture(workflow_name, input_obj, **kwargs):
                captured["suite_task_queue"] = input_obj.suite_task_queue
                captured["ci_task_queue"] = kwargs.get("task_queue")

            mock_client.start_workflow = _capture
            mock_temporal = AsyncMock(return_value=mock_client)

            with patch("app.routes.v1.github_webhooks._persist_change_set", mock_persist):
                with patch("app.temporal.get_temporal_client", mock_temporal):
                    with patch("app.routes.v1.github_webhooks._load_change_set", return_value=None):
                        client = TestClient(app, raise_server_exceptions=False)
                        resp = _post_webhook(client, _make_pr_payload())
                        assert resp.status_code == 202

            from app.config import get_settings
            settings = get_settings()
            assert captured["suite_task_queue"] == settings.temporal_task_queue
            assert captured["ci_task_queue"] == settings.temporal_ci_task_queue
        finally:
            _disable_flags()
