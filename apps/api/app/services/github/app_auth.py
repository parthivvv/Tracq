"""GitHub App authentication — JWT generation and installation token exchange.

The GitHub App authenticates via RS256 JWTs signed with the app's private key.
These JWTs are short-lived (10 min) and exchanged for installation access tokens
that can make API calls on behalf of the installation.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
import jwt

from app.config import get_settings

logger = logging.getLogger("tracq.github.auth")

# Cache installation tokens to avoid unnecessary token exchanges.
# Key: (installation_id, api_base_url), Value: (token, expires_at_epoch)
_token_cache: dict[tuple[int, str], tuple[str, float]] = {}


def _generate_app_jwt() -> str:
    """Generate a short-lived JWT for GitHub App authentication.

    Signed with the app's RS256 private key. Valid for 10 minutes.
    """
    settings = get_settings()

    if not settings.github_app_id or not settings.github_app_private_key:
        raise ValueError("GitHub App ID and private key must be configured")

    now = int(time.time())
    payload = {
        "iat": now - 60,  # Issued 60s ago to account for clock drift
        "exp": now + (10 * 60),  # Expires in 10 minutes
        "iss": settings.github_app_id,
    }

    return jwt.encode(payload, settings.github_app_private_key, algorithm="RS256")


async def get_installation_token(
    installation_id: int,
    api_base_url: str = "https://api.github.com",
) -> str:
    """Get an installation access token, using cache when valid.

    Exchanges the App JWT for an installation-scoped token via
    POST /app/installations/{id}/access_tokens.
    """
    cache_key = (installation_id, api_base_url)

    # Check cache — reuse if more than 5 minutes remaining
    if cache_key in _token_cache:
        token, expires_at = _token_cache[cache_key]
        if time.time() < expires_at - 300:
            return token

    app_jwt = _generate_app_jwt()

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{api_base_url}/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()

    data = resp.json()
    token = data["token"]
    # Parse expires_at ISO string to epoch
    from datetime import datetime, timezone

    expires_at_str = data.get("expires_at", "")
    try:
        expires_at = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        expires_at = time.time() + 3600  # Default 1 hour

    _token_cache[cache_key] = (token, expires_at)
    logger.debug(
        "Obtained installation token for %d (expires in %ds)",
        installation_id,
        int(expires_at - time.time()),
    )

    return token


def get_installation_token_sync(
    installation_id: int,
    api_base_url: str = "https://api.github.com",
) -> str:
    """Sync version of get_installation_token for Temporal worker activities.

    Same cache as the async version.
    """
    cache_key = (installation_id, api_base_url)

    if cache_key in _token_cache:
        token, expires_at = _token_cache[cache_key]
        if time.time() < expires_at - 300:
            return token

    app_jwt = _generate_app_jwt()

    with httpx.Client() as client:
        resp = client.post(
            f"{api_base_url}/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()

    data = resp.json()
    token = data["token"]
    from datetime import datetime, timezone

    expires_at_str = data.get("expires_at", "")
    try:
        expires_at = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        expires_at = time.time() + 3600

    _token_cache[cache_key] = (token, expires_at)
    return token
