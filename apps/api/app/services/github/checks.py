"""GitHub Checks API abstraction.

Creates and updates Check Runs on PRs. This is how Tracq
posts warn-mode results back to GitHub.

Provides both async (for API process) and sync (for Temporal worker) variants.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.github.api_client import GitHubAPIClient

logger = logging.getLogger("tracq.github.checks")

# --- Verdict to Check conclusion mapping ---
# Stage 3 is warn-mode only: all conclusions are non-blocking.
# Do NOT use "failure" or "action_required" in this stage.
VERDICT_TO_CONCLUSION = {
    "pass": "success",
    "warn": "neutral",
    "manual_review": "neutral",
    "error": "neutral",
}


async def create_check_run(
    client: GitHubAPIClient,
    owner: str,
    repo: str,
    head_sha: str,
    name: str = "Tracq Agent QA",
    status: str = "queued",
) -> dict[str, Any]:
    """Create a new Check Run on a commit.

    Returns the full Check Run response including the check_run_id.
    """
    payload = {
        "name": name,
        "head_sha": head_sha,
        "status": status,
    }

    result = await client.post(f"/repos/{owner}/{repo}/check-runs", json=payload)
    logger.info(
        "Created check run %s on %s/%s@%s",
        result.get("id"),
        owner,
        repo,
        head_sha[:8],
    )
    return result


async def update_check_run(
    client: GitHubAPIClient,
    owner: str,
    repo: str,
    check_run_id: int,
    status: str | None = None,
    conclusion: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """Update an existing Check Run.

    Args:
        status: "queued", "in_progress", "completed"
        conclusion: "success", "neutral", "failure", "action_required"
                    (only valid when status="completed")
        title: Short title for the check output
        summary: Markdown summary (shown in PR checks tab)
        text: Detailed markdown body (expandable section)
    """
    payload: dict[str, Any] = {}

    if status:
        payload["status"] = status
    if conclusion:
        payload["conclusion"] = conclusion

    output: dict[str, Any] = {}
    if title:
        output["title"] = title
    if summary:
        output["summary"] = summary
    if text:
        output["text"] = text
    if output:
        payload["output"] = output

    result = await client.patch(
        f"/repos/{owner}/{repo}/check-runs/{check_run_id}",
        json=payload,
    )
    logger.info(
        "Updated check run %d on %s/%s: status=%s conclusion=%s",
        check_run_id,
        owner,
        repo,
        status or "unchanged",
        conclusion or "none",
    )
    return result


# --- Sync variants for Temporal worker activities ---


def create_check_run_sync(
    client: GitHubAPIClient,
    owner: str,
    repo: str,
    head_sha: str,
    name: str = "Tracq Agent QA",
    status: str = "queued",
) -> dict[str, Any]:
    """Sync version of create_check_run for Temporal worker activities."""
    payload = {
        "name": name,
        "head_sha": head_sha,
        "status": status,
    }
    result = client.post_sync(f"/repos/{owner}/{repo}/check-runs", json=payload)
    logger.info("Created check run %s on %s/%s@%s (sync)", result.get("id"), owner, repo, head_sha[:8])
    return result


def update_check_run_sync(
    client: GitHubAPIClient,
    owner: str,
    repo: str,
    check_run_id: int,
    status: str | None = None,
    conclusion: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """Sync version of update_check_run for Temporal worker activities."""
    payload: dict[str, Any] = {}
    if status:
        payload["status"] = status
    if conclusion:
        payload["conclusion"] = conclusion

    output: dict[str, Any] = {}
    if title:
        output["title"] = title
    if summary:
        output["summary"] = summary
    if text:
        output["text"] = text
    if output:
        payload["output"] = output

    result = client.patch_sync(f"/repos/{owner}/{repo}/check-runs/{check_run_id}", json=payload)
    logger.info("Updated check run %d on %s/%s (sync): conclusion=%s", check_run_id, owner, repo, conclusion or "none")
    return result
