"""GitHub App webhook endpoint.

Receives webhooks from GitHub, verifies HMAC signatures, durably
persists a ChangeSet, and returns 202 BEFORE any heavy processing.

Classification and downstream work happen in a background task
(or Temporal workflow in Checkpoint 3).

This endpoint is PUBLIC (no bearer token) but HMAC-verified.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.feature_flags import FeatureFlags
from app.services.github.webhook_verifier import verify_webhook_signature

logger = logging.getLogger("tracq.github.webhooks")

router = APIRouter(prefix="/github", tags=["github"])


@router.post("/webhooks", status_code=status.HTTP_202_ACCEPTED, response_model=None)
async def handle_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, Any] | Response:
    """Receive and verify GitHub webhooks.

    1. Verify HMAC signature
    2. Persist ChangeSet (durable — survives process crash)
    3. Return 202 immediately
    4. Classification runs in background AFTER response
    """
    if not FeatureFlags.use_github_app():
        return {"status": "disabled", "message": "GitHub App integration is not enabled"}

    settings = get_settings()

    # Read raw body for signature verification
    body = await request.body()

    # Verify signature
    signature = request.headers.get("X-Hub-Signature-256")
    if not settings.github_webhook_secret:
        logger.error("GitHub webhook secret not configured")
        return Response(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

    if not verify_webhook_signature(body, signature, settings.github_webhook_secret):
        logger.warning("Webhook signature verification failed")
        return Response(
            content='{"error": "Invalid signature"}',
            status_code=status.HTTP_401_UNAUTHORIZED,
            media_type="application/json",
        )

    # Parse event
    event_type = request.headers.get("X-GitHub-Event", "")
    delivery_id = request.headers.get("X-GitHub-Delivery", "")
    payload = await request.json()

    logger.info("Received webhook: event=%s delivery=%s", event_type, delivery_id)

    # Route by event type — persist ChangeSet synchronously BEFORE returning 202.
    if event_type == "pull_request":
        action = payload.get("action", "")
        if action in ("opened", "reopened", "synchronize"):
            result = await _persist_change_set(payload, settings)

            if result["outcome"] == "failed":
                # Durable persistence failed — return 500 so GitHub retries
                return Response(
                    content='{"error": "Failed to persist change set"}',
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    media_type="application/json",
                )

            if result["outcome"] == "not_ready":
                # Installation unknown or unclaimed — return 503 so GitHub retries
                # after the user installs/claims. PRs are NOT silently dropped.
                return Response(
                    content='{"error": "Installation not ready — install and claim first"}',
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    media_type="application/json",
                )

            if result["outcome"] in ("created", "resume"):
                change_set_id = result["change_set_id"]

                if FeatureFlags.use_temporal_workflow() and FeatureFlags.use_change_intelligence():
                    # Dispatch durable Temporal workflow on CI queue.
                    # If this fails, return 500 so GitHub retries — do NOT
                    # silently acknowledge a ChangeSet that will never be processed.
                    started = await _start_change_intelligence_workflow(
                        change_set_id, settings,
                    )
                    if not started:
                        return Response(
                            content='{"error": "Failed to start change intelligence workflow"}',
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            media_type="application/json",
                        )
                elif FeatureFlags.use_change_intelligence():
                    # Fallback: in-process background classification
                    background_tasks.add_task(
                        _background_classify,
                        change_set_id,
                        settings,
                        payload,
                    )
                # else: neither flag is on, ChangeSet stays RECEIVED (no processing)

            # "skip" outcome: already processed, return 202 with no background work
        else:
            logger.debug("Ignoring PR action: %s", action)
    elif event_type == "installation":
        action = payload.get("action", "")
        success = True
        if action in ("created", "new_permissions_accepted", "unsuspend"):
            success = await _handle_installation_created(payload, settings)
        elif action == "deleted":
            success = await _handle_installation_removed(payload, settings)
        elif action == "suspend":
            success = await _handle_installation_suspended(payload, settings)
        else:
            logger.debug("Ignoring installation action: %s", action)

        if not success:
            return Response(
                content='{"error": "Failed to persist installation"}',
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                media_type="application/json",
            )
    else:
        logger.debug("Ignoring event type: %s", event_type)

    return {"status": "accepted", "event": event_type, "delivery_id": delivery_id}


async def _persist_change_set(
    payload: dict[str, Any],
    settings: Any,
) -> dict[str, Any]:
    """Persist a ChangeSet row synchronously before returning 202.

    Returns a result dict with:
    - outcome: "created" | "resume" | "skip" | "not_ready" | "failed"
    - change_set_id: UUID string (present for created/resume)

    Outcomes:
    - created: new ChangeSet persisted, needs classification
    - resume: existing RECEIVED/ERRORED ChangeSet, needs reclassification
    - skip: already CLASSIFIED/PLANNED/DECIDED, no work needed
    - not_ready: installation unknown, not ACTIVE, or unclaimed (503 retryable)
    - failed: durable persistence failed, webhook should return 500
    """
    pr = payload.get("pull_request", {})
    repo = payload.get("repository", {})
    installation = payload.get("installation", {})

    installation_github_id = installation.get("id")
    repo_full_name = repo.get("full_name", "")
    repo_owner = repo.get("owner", {}).get("login", "")
    repo_name = repo.get("name", "")
    pr_number = pr.get("number", 0)
    pr_title = pr.get("title", "")
    pr_author = pr.get("user", {}).get("login", "")
    base_sha = pr.get("base", {}).get("sha", "")
    head_sha = pr.get("head", {}).get("sha", "")

    if not all([installation_github_id, repo_full_name, pr_number, head_sha]):
        logger.warning("PR webhook missing required fields")
        return {"outcome": "skip"}

    engine = create_async_engine(settings.database_url, pool_size=1)
    async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session_factory() as db:
            from app.models.change_set import ChangeSetStatus
            from app.repositories.change_set_repo import ChangeSetRepository
            from app.repositories.github_repo import GitHubRepository

            github_repo = GitHubRepository(db)
            api_base_url = settings.github_api_base_url

            from app.models.github_installation import InstallationStatus

            inst = await github_repo.get_installation_by_github_id(
                installation_github_id, api_base_url,
            )
            if not inst:
                logger.warning(
                    "No installation found for GitHub ID %d at %s — "
                    "returning retryable error so GitHub redelivers after install",
                    installation_github_id, api_base_url,
                )
                return {"outcome": "not_ready"}

            if inst.status != InstallationStatus.ACTIVE:
                logger.info(
                    "Installation %d is %s — "
                    "returning retryable error until reactivated",
                    installation_github_id, inst.status.value,
                )
                return {"outcome": "not_ready"}

            if not inst.org_id:
                logger.info(
                    "Installation %d exists but unclaimed — "
                    "returning retryable error so GitHub redelivers after claim",
                    installation_github_id,
                )
                return {"outcome": "not_ready"}

            cs_repo = ChangeSetRepository(db)

            # Check for existing ChangeSet
            existing = await cs_repo.get_by_pr_sha(
                org_id=inst.org_id,
                installation_id=inst.id,
                repo_full_name=repo_full_name,
                pr_number=pr_number,
                head_sha=head_sha,
            )

            if existing:
                # Redelivery handling: resume RECEIVED/ERRORED, skip others
                if existing.status in (ChangeSetStatus.RECEIVED, ChangeSetStatus.ERRORED):
                    logger.info(
                        "Resuming %s ChangeSet %s for %s PR#%d@%s",
                        existing.status.value, existing.id,
                        repo_full_name, pr_number, head_sha[:8],
                    )
                    return {"outcome": "resume", "change_set_id": str(existing.id)}
                else:
                    logger.info(
                        "ChangeSet %s already %s for %s PR#%d@%s — skipping",
                        existing.id, existing.status.value,
                        repo_full_name, pr_number, head_sha[:8],
                    )
                    return {"outcome": "skip"}

            # Create new ChangeSet — RECEIVED status
            cs = await cs_repo.create(
                org_id=inst.org_id,
                installation_id=inst.id,
                repo_owner=repo_owner,
                repo_name=repo_name,
                pr_number=pr_number,
                pr_title=pr_title[:1000],
                pr_author=pr_author,
                base_sha=base_sha,
                head_sha=head_sha,
            )
            await db.commit()

            logger.info(
                "Created ChangeSet %s for %s PR#%d@%s",
                cs.id, repo_full_name, pr_number, head_sha[:8],
            )
            return {"outcome": "created", "change_set_id": str(cs.id)}

    except Exception:
        logger.exception(
            "Failed to persist ChangeSet for %s PR#%d",
            repo_full_name, pr_number,
        )
        return {"outcome": "failed"}
    finally:
        await engine.dispose()


async def _handle_installation_created(payload: dict[str, Any], settings: Any) -> bool:
    """Persist a GitHub App installation (unclaimed, org_id=NULL).

    The user claims it later via POST /bindings/installations/claim.
    No heuristic org matching. Returns False on persistence failure.
    """
    installation = payload.get("installation", {})
    account = installation.get("account", {})

    installation_id = installation.get("id")
    account_login = account.get("login", "")
    account_type = account.get("type", "Organization")

    if not installation_id or not account_login:
        return True  # Not a failure, just incomplete data

    engine = create_async_engine(settings.database_url, pool_size=1)
    async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session_factory() as db:
            from app.repositories.github_repo import GitHubRepository

            github_repo = GitHubRepository(db)
            await github_repo.upsert_installation(
                installation_id=installation_id,
                account_login=account_login,
                account_type=account_type,
                api_base_url=settings.github_api_base_url,
            )
            await db.commit()
            logger.info("Installation %d persisted (unclaimed)", installation_id)
            return True
    except Exception:
        logger.exception("Failed to persist installation %d", installation_id)
        return False
    finally:
        await engine.dispose()


async def _handle_installation_removed(payload: dict[str, Any], settings: Any) -> bool:
    """Handle GitHub App installation deleted event. Returns False on failure."""
    installation = payload.get("installation", {})
    installation_id = installation.get("id")
    if not installation_id:
        return True

    engine = create_async_engine(settings.database_url, pool_size=1)
    async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session_factory() as db:
            from app.repositories.github_repo import GitHubRepository

            github_repo = GitHubRepository(db)
            await github_repo.remove_installation(
                installation_id, settings.github_api_base_url,
            )
            await db.commit()
            logger.info("Installation %d removed", installation_id)
            return True
    except Exception:
        logger.exception("Failed to handle installation removed %d", installation_id)
        return False
    finally:
        await engine.dispose()


async def _handle_installation_suspended(payload: dict[str, Any], settings: Any) -> bool:
    """Handle GitHub App installation suspended event. Returns False on failure."""
    installation = payload.get("installation", {})
    installation_id = installation.get("id")
    if not installation_id:
        return True

    engine = create_async_engine(settings.database_url, pool_size=1)
    async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session_factory() as db:
            from app.repositories.github_repo import GitHubRepository

            github_repo = GitHubRepository(db)
            await github_repo.suspend_installation(
                installation_id, settings.github_api_base_url,
            )
            await db.commit()
            logger.info("Installation %d suspended", installation_id)
            return True
    except Exception:
        logger.exception("Failed to handle installation suspended %d", installation_id)
        return False
    finally:
        await engine.dispose()


def _background_classify(
    change_set_id: str,
    settings: Any,
    payload: dict[str, Any],
) -> None:
    """Background task: classify files and map agents AFTER 202 response.

    This is a sync function that FastAPI runs in a thread pool.
    In Checkpoint 3, this will be replaced by a Temporal workflow dispatch.
    """
    import asyncio

    asyncio.run(_async_classify(change_set_id, settings, payload))


async def _async_classify(
    change_set_id: str,
    settings: Any,
    payload: dict[str, Any],
) -> None:
    """Async classification implementation."""
    from uuid import UUID

    from app.feature_flags import FeatureFlags

    if not FeatureFlags.use_change_intelligence():
        return

    engine = create_async_engine(settings.database_url, pool_size=1)
    async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session_factory() as db:
            from app.models.change_set import ChangeSetStatus
            from app.repositories.change_set_repo import ChangeSetRepository
            from app.repositories.github_repo import GitHubRepository
            from app.services.change_intelligence.agent_mapper import (
                get_affected_agent_ids,
                map_files_to_agents,
            )
            from app.services.change_intelligence.diff_classifier import (
                classify_files,
                summarize_classifications,
            )
            from app.services.github.api_client import GitHubAPIClient

            cs_repo = ChangeSetRepository(db)
            cs = await cs_repo.get(UUID(change_set_id), UUID("00000000-0000-0000-0000-000000000000"))

            # Fallback: look up by ID without org scoping for background task
            if not cs:
                from sqlalchemy import select
                from app.models.change_set import ChangeSet

                result = await db.execute(
                    select(ChangeSet).where(ChangeSet.id == UUID(change_set_id))
                )
                cs = result.scalar_one_or_none()

            if not cs:
                logger.error("ChangeSet %s not found for classification", change_set_id)
                return

            # Resolve installation for GitHub API calls
            github_repo = GitHubRepository(db)
            inst = await github_repo.get_installation(cs.installation_id, cs.org_id)
            if not inst:
                logger.error("Installation not found for ChangeSet %s", change_set_id)
                cs.status = ChangeSetStatus.ERRORED
                cs.error_message = "Installation not found"
                await db.commit()
                return

            try:
                # Fetch PR files from GitHub
                client = GitHubAPIClient(
                    installation_id=inst.installation_id,
                    api_base_url=inst.api_base_url,
                )
                raw_files = await client.get_pull_request_files(
                    cs.repo_owner, cs.repo_name, cs.pr_number,
                )

                # Classify
                file_infos = [
                    {
                        "file_path": f.get("filename", ""),
                        "change_type": f.get("status", "modified"),
                        "patch_preview": (f.get("patch", "") or "")[:5000],
                    }
                    for f in raw_files
                ]
                classifications = classify_files(file_infos)
                summary = summarize_classifications(classifications)

                # Map agents
                bindings = await github_repo.list_bindings_for_repo(
                    org_id=cs.org_id,
                    installation_id=cs.installation_id,
                    repo_full_name=cs.repo_full_name,
                )
                file_to_agents = map_files_to_agents(classifications, bindings)
                affected_agent_ids = get_affected_agent_ids(classifications, bindings)

                # Persist files
                file_rows = [
                    {
                        "file_path": fc.file_path,
                        "change_type": fc.change_type,
                        "patch_preview": next(
                            (fi.get("patch_preview", "")
                             for fi in file_infos
                             if fi["file_path"] == fc.file_path),
                            "",
                        ),
                        "categories": fc.categories,
                        "matched_agent_ids": file_to_agents.get(fc.file_path, []),
                    }
                    for fc in classifications
                ]
                await cs_repo.add_files(cs.id, file_rows)

                # Update summary and status
                summary["affected_agent_ids"] = affected_agent_ids
                await cs_repo.set_classification(cs, summary)
                await db.commit()

                logger.info(
                    "Classified ChangeSet %s: %d files, %d agents",
                    cs.id, len(classifications), len(affected_agent_ids),
                )

            except Exception:
                logger.exception("Classification failed for ChangeSet %s", change_set_id)
                cs.status = ChangeSetStatus.ERRORED
                cs.error_message = "Classification failed"
                await db.commit()

    except Exception:
        logger.exception("Background classify failed for %s", change_set_id)
    finally:
        await engine.dispose()


async def _start_change_intelligence_workflow(
    change_set_id: str,
    settings: Any,
) -> bool:
    """Start a ChangeIntelligenceWorkflow on the CI Temporal queue.

    Uses a stable workflow ID so redeliveries are idempotent.
    Duplicates surface as either WorkflowAlreadyStartedError (typed) or
    RPCError with ALREADY_EXISTS status (raw). Both are caught and treated
    as idempotent success.

    Returns True if the workflow was started (or already running).
    Returns False on failure — the caller MUST return 500 so GitHub retries.
    """
    from temporalio.exceptions import WorkflowAlreadyStartedError
    from temporalio.service import RPCError, RPCStatusCode

    from app.temporal import get_temporal_client
    from app.workflows_shared import ChangeIntelligenceInput

    workflow_id = f"change-intel-{change_set_id}"

    try:
        client = await get_temporal_client()
        await client.start_workflow(
            "ChangeIntelligenceWorkflow",
            ChangeIntelligenceInput(
                change_set_id=change_set_id,
                suite_task_queue=settings.temporal_task_queue,
            ),
            id=workflow_id,
            task_queue=settings.temporal_ci_task_queue,
        )
        logger.info(
            "Started ChangeIntelligenceWorkflow %s for ChangeSet %s",
            workflow_id, change_set_id,
        )

        # Persist workflow_id on the ChangeSet for observability
        engine = create_async_engine(settings.database_url, pool_size=1)
        async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with async_session_factory() as db:
                from app.repositories.change_set_repo import ChangeSetRepository

                cs_repo = ChangeSetRepository(db)
                cs = await _load_change_set(db, change_set_id)
                if cs:
                    await cs_repo.set_workflow_id(cs, workflow_id)
                    await db.commit()
        finally:
            await engine.dispose()

        return True

    except WorkflowAlreadyStartedError:
        # The temporalio client converts ALREADY_EXISTS gRPC status into
        # this typed exception when details are present. Idempotent.
        logger.info(
            "ChangeIntelligenceWorkflow %s already started (redelivery, typed)",
            workflow_id,
        )
        return True

    except RPCError as e:
        if e.status == RPCStatusCode.ALREADY_EXISTS:
            # Fallback: raw RPC error without typed conversion. Idempotent.
            logger.info(
                "ChangeIntelligenceWorkflow %s already started (redelivery, rpc)",
                workflow_id,
            )
            return True
        logger.exception(
            "Temporal RPC error starting workflow for ChangeSet %s",
            change_set_id,
        )
        return False

    except Exception:
        logger.exception(
            "Failed to start ChangeIntelligenceWorkflow for ChangeSet %s",
            change_set_id,
        )
        return False


async def _load_change_set(db: AsyncSession, change_set_id: str) -> Any:
    """Load a ChangeSet by ID for workflow_id persistence."""
    from sqlalchemy import select as sa_select

    from app.models.change_set import ChangeSet

    result = await db.execute(
        sa_select(ChangeSet).where(ChangeSet.id == UUID(change_set_id))
    )
    return result.scalar_one_or_none()
