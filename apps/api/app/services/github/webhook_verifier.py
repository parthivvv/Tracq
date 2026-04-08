"""GitHub webhook HMAC-SHA256 signature verification.

Verifies that incoming webhook payloads are authentically from GitHub
by checking the X-Hub-Signature-256 header against a shared secret.
"""

from __future__ import annotations

import hashlib
import hmac
import logging

logger = logging.getLogger("tracq.github.webhooks")


def verify_webhook_signature(
    payload_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """Verify a GitHub webhook signature.

    Args:
        payload_body: Raw request body bytes.
        signature_header: Value of X-Hub-Signature-256 header (e.g., "sha256=abc123...").
        secret: The webhook secret configured in the GitHub App.

    Returns:
        True if the signature is valid, False otherwise.
    """
    if not signature_header:
        logger.warning("Webhook missing X-Hub-Signature-256 header")
        return False

    if not payload_body:
        logger.warning("Webhook has empty body")
        return False

    if not signature_header.startswith("sha256="):
        logger.warning("Webhook signature does not start with sha256=")
        return False

    expected_signature = signature_header[7:]  # Strip "sha256=" prefix

    computed = hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(computed, expected_signature)
