"""Webhook HMAC-SHA256 signature verification tests."""

from __future__ import annotations

import hashlib
import hmac

from app.services.github.webhook_verifier import verify_webhook_signature

_TEST_SECRET = "test-webhook-secret-12345"
_TEST_PAYLOAD = b'{"action":"opened","number":1}'


def _make_signature(payload: bytes, secret: str) -> str:
    """Compute a valid GitHub webhook signature."""
    mac = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def test_valid_signature_accepted():
    sig = _make_signature(_TEST_PAYLOAD, _TEST_SECRET)
    assert verify_webhook_signature(_TEST_PAYLOAD, sig, _TEST_SECRET) is True


def test_invalid_signature_rejected():
    sig = _make_signature(_TEST_PAYLOAD, "wrong-secret")
    assert verify_webhook_signature(_TEST_PAYLOAD, sig, _TEST_SECRET) is False


def test_missing_signature_rejected():
    assert verify_webhook_signature(_TEST_PAYLOAD, None, _TEST_SECRET) is False


def test_empty_signature_rejected():
    assert verify_webhook_signature(_TEST_PAYLOAD, "", _TEST_SECRET) is False


def test_empty_body_rejected():
    sig = _make_signature(b"", _TEST_SECRET)
    assert verify_webhook_signature(b"", sig, _TEST_SECRET) is False


def test_malformed_signature_rejected():
    """Signature without sha256= prefix should be rejected."""
    mac = hmac.new(_TEST_SECRET.encode(), _TEST_PAYLOAD, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(_TEST_PAYLOAD, mac, _TEST_SECRET) is False


def test_signature_timing_safe():
    """verify uses hmac.compare_digest (constant-time comparison)."""
    # This is a code-level assertion — verify the function uses compare_digest
    import inspect

    source = inspect.getsource(verify_webhook_signature)
    assert "compare_digest" in source
