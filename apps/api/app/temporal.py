"""Temporal client factory for the API control plane.

Provides a singleton async Temporal client that routes workflows
to the tracq-workers task queue.
"""

from __future__ import annotations

import logging

from temporalio.client import Client

from app.config import get_settings

logger = logging.getLogger("tracq.temporal")

_client: Client | None = None


async def get_temporal_client() -> Client:
    """Get or create the Temporal client singleton."""
    global _client
    if _client is not None:
        return _client

    settings = get_settings()
    _client = await Client.connect(settings.temporal_address)
    logger.info("Connected to Temporal at %s", settings.temporal_address)
    return _client
