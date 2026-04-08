"""Authenticated GitHub REST API client.

Uses installation tokens for API calls. Supports configurable
base URL for GitHub Enterprise Server.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.services.github.app_auth import get_installation_token

logger = logging.getLogger("tracq.github.api")

_GITHUB_API_VERSION = "2022-11-28"


class GitHubAPIClient:
    """Authenticated GitHub API client scoped to an installation.

    Uses installation tokens (not App JWT) for all API calls.
    Tokens are cached and refreshed automatically.
    """

    def __init__(
        self,
        installation_id: int,
        api_base_url: str = "https://api.github.com",
    ) -> None:
        self.installation_id = installation_id
        self.api_base_url = api_base_url.rstrip("/")

    async def _get_headers(self) -> dict[str, str]:
        token = await get_installation_token(self.installation_id, self.api_base_url)
        return {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }

    async def get(self, path: str) -> dict[str, Any]:
        """GET request to GitHub API."""
        headers = await self._get_headers()
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.api_base_url}{path}",
                headers=headers,
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()

    async def post(self, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        """POST request to GitHub API."""
        headers = await self._get_headers()
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.api_base_url}{path}",
                headers=headers,
                json=json or {},
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()

    async def patch(self, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        """PATCH request to GitHub API."""
        headers = await self._get_headers()
        async with httpx.AsyncClient() as client:
            resp = await client.patch(
                f"{self.api_base_url}{path}",
                headers=headers,
                json=json or {},
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()

    async def get_pull_request_files(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Get the list of changed files in a PR.

        Paginates automatically. Returns all files.
        """
        files: list[dict[str, Any]] = []
        page = 1

        while True:
            data = await self.get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/files?per_page=100&page={page}"
            )
            if not data:
                break
            files.extend(data)
            if len(data) < 100:
                break
            page += 1

        return files

    def get_pull_request_files_sync(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Sync version of get_pull_request_files for Temporal worker activities.

        Temporal runs sync activities in a thread pool, so blocking I/O is fine.
        Uses sync httpx and sync token acquisition.
        """
        from app.services.github.app_auth import get_installation_token_sync

        token = get_installation_token_sync(self.installation_id, self.api_base_url)
        headers = {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }

        files: list[dict[str, Any]] = []
        page = 1

        with httpx.Client(timeout=30.0) as client:
            while True:
                resp = client.get(
                    f"{self.api_base_url}/repos/{owner}/{repo}/pulls/{pr_number}/files?per_page=100&page={page}",
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
                if not data:
                    break
                files.extend(data)
                if len(data) < 100:
                    break
                page += 1

        return files

    def _get_headers_sync(self) -> dict[str, str]:
        """Sync header generation for worker activities."""
        from app.services.github.app_auth import get_installation_token_sync

        token = get_installation_token_sync(self.installation_id, self.api_base_url)
        return {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }

    def post_sync(self, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        """Sync POST for Temporal worker activities."""
        headers = self._get_headers_sync()
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                f"{self.api_base_url}{path}",
                headers=headers,
                json=json or {},
            )
            resp.raise_for_status()
            return resp.json()

    def patch_sync(self, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        """Sync PATCH for Temporal worker activities."""
        headers = self._get_headers_sync()
        with httpx.Client(timeout=30.0) as client:
            resp = client.patch(
                f"{self.api_base_url}{path}",
                headers=headers,
                json=json or {},
            )
            resp.raise_for_status()
            return resp.json()
