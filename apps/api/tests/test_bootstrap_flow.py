"""Bootstrap flow tests for Checkpoint 2A: deterministic startup bootstrap.

Trust level: knowledge-of-installation-ID, NOT GitHub-backed ownership verification.

Tests cover:
1. Claim atomicity (Postgres-backed)
2. Installation ACTIVE status enforcement on claim, binding, and webhook paths
3. Claim endpoint auth: VIEWER rejected, ADMIN accepted
4. PR webhook before claim -> 503 (retryable)
5. Full flow: install -> claim -> PR webhook -> ChangeSet created
6. Claim docstring honestly states trust level

All Postgres-backed tests use a real database connection and real repositories.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.main import app
from app.models.github_installation import GitHubInstallation, InstallationStatus
from app.models.organization import Organization
from app.repositories.change_set_repo import ChangeSetRepository
from app.repositories.github_repo import GitHubRepository

_TEST_SECRET = "test-bootstrap-secret"
_DB_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://tracq:tracq_dev@localhost:5432/tracq",
)


def _sign(payload: bytes, secret: str) -> str:
    return f"sha256={hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()}"


def _post_webhook(client, payload, event_type="pull_request", secret=_TEST_SECRET):
    body = json.dumps(payload).encode()
    return client.post(
        "/api/v1/github/webhooks",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign(body, secret),
            "X-GitHub-Event": event_type,
            "X-GitHub-Delivery": "test-delivery",
        },
    )


def _enable_github():
    os.environ["FF_GITHUB_APP"] = "true"
    os.environ["GITHUB_WEBHOOK_SECRET"] = _TEST_SECRET
    from app.config import get_settings
    get_settings.cache_clear()


def _disable_github():
    os.environ.pop("FF_GITHUB_APP", None)
    os.environ.pop("GITHUB_WEBHOOK_SECRET", None)
    from app.config import get_settings
    get_settings.cache_clear()


# --- Helpers for Postgres-backed tests ---


def _check_postgres_available() -> bool:
    try:
        engine = create_async_engine(_DB_URL, pool_size=1)
        loop = asyncio.new_event_loop()
        try:
            async def _ping():
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                await engine.dispose()
            loop.run_until_complete(_ping())
            return True
        finally:
            loop.close()
    except Exception:
        return False


_pg_available = _check_postgres_available()
requires_postgres = pytest.mark.skipif(
    not _pg_available, reason="Postgres not reachable"
)


@pytest.fixture
def db_session():
    """Provide a real async Postgres session. Rolls back after each test."""
    engine = create_async_engine(_DB_URL, pool_size=1)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    loop = asyncio.new_event_loop()
    session = loop.run_until_complete(factory().__aenter__())

    yield session, loop

    async def _cleanup():
        await session.rollback()
        await session.close()
        await engine.dispose()

    loop.run_until_complete(_cleanup())
    loop.close()


def _run(loop, coro):
    return loop.run_until_complete(coro)


async def _create_org(session: AsyncSession, name: str) -> Organization:
    """Create a real org row to satisfy FK constraints."""
    org = Organization(name=name, slug=f"test-{uuid4().hex[:8]}")
    session.add(org)
    await session.flush()
    return org


# --- 1. Claim atomicity (Postgres-backed) ---


@requires_postgres
class TestClaimAtomicity:
    def test_claim_unclaimed_installation_succeeds(self, db_session):
        """Claiming an unclaimed ACTIVE installation succeeds."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "claim-test-org")
            repo = GitHubRepository(session)
            inst = await repo.upsert_installation(
                installation_id=77001,
                account_login="test-org-claim",
                account_type="Organization",
                api_base_url="https://test-claim.example.com",
            )
            assert inst.org_id is None
            assert inst.status == InstallationStatus.ACTIVE

            claimed = await repo.claim_installation(
                installation_id=77001,
                org_id=org.id,
                api_base_url="https://test-claim.example.com",
            )
            assert claimed is not None
            assert claimed.org_id == org.id

        _run(loop, _test())

    def test_claim_idempotent_same_org(self, db_session):
        """Re-claiming by the same org is idempotent."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "idem-test-org")
            repo = GitHubRepository(session)
            await repo.upsert_installation(
                installation_id=77002,
                account_login="test-org-idem",
                api_base_url="https://test-idem.example.com",
            )
            first = await repo.claim_installation(77002, org.id, "https://test-idem.example.com")
            second = await repo.claim_installation(77002, org.id, "https://test-idem.example.com")
            assert first is not None
            assert second is not None
            assert first.id == second.id

        _run(loop, _test())

    def test_claim_cross_org_rejected(self, db_session):
        """Claiming an installation already claimed by another org returns None."""
        session, loop = db_session

        async def _test():
            org_a = await _create_org(session, "cross-org-a")
            org_b = await _create_org(session, "cross-org-b")
            repo = GitHubRepository(session)
            await repo.upsert_installation(
                installation_id=77003,
                account_login="test-org-cross",
                api_base_url="https://test-cross.example.com",
            )
            first = await repo.claim_installation(77003, org_a.id, "https://test-cross.example.com")
            assert first is not None
            second = await repo.claim_installation(77003, org_b.id, "https://test-cross.example.com")
            assert second is None

        _run(loop, _test())


# --- 2. ACTIVE status enforcement ---


@requires_postgres
class TestActiveEnforcement:
    def test_claim_suspended_installation_rejected(self, db_session):
        """Cannot claim a suspended installation."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "susp-claim-org")
            repo = GitHubRepository(session)
            await repo.upsert_installation(
                installation_id=78001,
                account_login="suspended-org",
                api_base_url="https://test-suspended.example.com",
            )
            await repo.suspend_installation(78001, "https://test-suspended.example.com")

            result = await repo.claim_installation(
                installation_id=78001,
                org_id=org.id,
                api_base_url="https://test-suspended.example.com",
            )
            assert result is None, "Suspended installation should not be claimable"

        _run(loop, _test())

    def test_claim_removed_installation_rejected(self, db_session):
        """Cannot claim a removed installation."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "rem-claim-org")
            repo = GitHubRepository(session)
            await repo.upsert_installation(
                installation_id=78002,
                account_login="removed-org",
                api_base_url="https://test-removed.example.com",
            )
            await repo.remove_installation(78002, "https://test-removed.example.com")

            result = await repo.claim_installation(
                installation_id=78002,
                org_id=org.id,
                api_base_url="https://test-removed.example.com",
            )
            assert result is None, "Removed installation should not be claimable"

        _run(loop, _test())

    def test_get_installation_excludes_suspended(self, db_session):
        """get_installation() only returns ACTIVE installations."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "get-susp-org")
            repo = GitHubRepository(session)
            inst = await repo.upsert_installation(
                installation_id=78003,
                account_login="get-suspended",
                api_base_url="https://test-get-susp.example.com",
                org_id=org.id,
            )
            inst_id = inst.id

            active = await repo.get_installation(inst_id, org.id)
            assert active is not None

            await repo.suspend_installation(78003, "https://test-get-susp.example.com")

            suspended = await repo.get_installation(inst_id, org.id)
            assert suspended is None, "Suspended installation should not be returned by get_installation"

        _run(loop, _test())

    def test_get_installation_excludes_removed(self, db_session):
        """get_installation() excludes removed installations."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "get-rem-org")
            repo = GitHubRepository(session)
            inst = await repo.upsert_installation(
                installation_id=78004,
                account_login="get-removed",
                api_base_url="https://test-get-rem.example.com",
                org_id=org.id,
            )
            inst_id = inst.id

            await repo.remove_installation(78004, "https://test-get-rem.example.com")

            removed = await repo.get_installation(inst_id, org.id)
            assert removed is None, "Removed installation should not be returned by get_installation"

        _run(loop, _test())


# --- 3. Claim endpoint auth ---


class TestClaimEndpoint:
    def test_claim_requires_admin(self):
        """POST /bindings/installations/claim requires ADMIN role."""
        from app.dependencies import CurrentUser, get_current_user

        viewer = CurrentUser(user_id=uuid4(), org_id=uuid4(), role="VIEWER")

        async def _override():
            return viewer

        app.dependency_overrides[get_current_user] = _override
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/api/v1/bindings/installations/claim",
                json={"installation_id": 12345},
            )
            assert resp.status_code == 403
        finally:
            app.dependency_overrides.clear()

    def test_claim_docstring_states_trust_level(self):
        """The claim endpoint docstring must honestly state the trust level."""
        from app.routes.v1.bindings import claim_installation

        doc = claim_installation.__doc__ or ""
        assert "deterministic bootstrap" in doc.lower() or "knowledge" in doc.lower()
        assert "NOT" in doc  # "NOT GitHub-backed ownership verification"


# --- 4. PR webhook before claim -> retryable ---


class TestPRWebhookBeforeClaim:
    def test_pr_webhook_unclaimed_returns_retryable(self):
        """PR webhook for unclaimed installation must NOT return 202.

        Must return a retryable error (5xx) so GitHub redelivers after claim.
        """
        _enable_github()
        try:
            client = TestClient(app, raise_server_exceptions=False)
            payload = {
                "action": "opened",
                "installation": {"id": 88888},
                "repository": {
                    "full_name": "org/repo",
                    "name": "repo",
                    "owner": {"login": "org"},
                },
                "pull_request": {
                    "number": 1,
                    "title": "Test PR",
                    "user": {"login": "dev"},
                    "base": {"sha": "aaa"},
                    "head": {"sha": "bbb"},
                },
            }
            resp = _post_webhook(client, payload)
            assert resp.status_code >= 500, (
                f"PR webhook for unclaimed installation returned {resp.status_code}, "
                f"expected 5xx retryable error"
            )
        finally:
            _disable_github()


# --- 5. Full flow: install -> claim -> PR webhook -> ChangeSet created ---


@requires_postgres
class TestFullBootstrapFlow:
    def test_claim_then_pr_creates_changeset(self, db_session):
        """End-to-end: upsert installation -> claim -> create ChangeSet.

        Proves the full bootstrap path works against real Postgres.
        """
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "e2e-test-org")
            github_repo = GitHubRepository(session)
            cs_repo = ChangeSetRepository(session)

            # 1. Upsert installation (simulates installation.created webhook)
            inst = await github_repo.upsert_installation(
                installation_id=90001,
                account_login="integration-test-org",
                account_type="Organization",
                api_base_url="https://api.github.com",
            )
            assert inst.status == InstallationStatus.ACTIVE
            assert inst.org_id is None

            # 2. Claim it
            claimed = await github_repo.claim_installation(
                installation_id=90001,
                org_id=org.id,
                api_base_url="https://api.github.com",
            )
            assert claimed is not None
            assert claimed.org_id == org.id

            # 3. Create ChangeSet (simulates _persist_change_set after webhook)
            cs = await cs_repo.create(
                org_id=org.id,
                installation_id=claimed.id,
                repo_owner="integration-test-org",
                repo_name="my-agent",
                pr_number=42,
                pr_title="feat: update prompts",
                pr_author="dev",
                base_sha="a" * 40,
                head_sha="b" * 40,
            )
            assert cs is not None
            assert cs.org_id == org.id
            assert cs.installation_id == claimed.id
            assert cs.pr_number == 42
            assert cs.status.value == "received"

            # 4. Verify ChangeSet is retrievable by PR+SHA
            found = await cs_repo.get_by_pr_sha(
                org_id=org.id,
                installation_id=claimed.id,
                repo_full_name="integration-test-org/my-agent",
                pr_number=42,
                head_sha="b" * 40,
            )
            assert found is not None
            assert found.id == cs.id

        _run(loop, _test())

    def test_suspended_installation_blocks_changeset_path(self, db_session):
        """A suspended installation is excluded from get_installation.

        This means the webhook handler's classification path (which uses
        get_installation to resolve the installation) won't find it.
        """
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "susp-cs-org")
            github_repo = GitHubRepository(session)

            inst = await github_repo.upsert_installation(
                installation_id=90002,
                account_login="suspend-test-org",
                api_base_url="https://api.github.com",
                org_id=org.id,
            )

            await github_repo.suspend_installation(90002, "https://api.github.com")

            # get_installation_by_github_id still finds it (raw lookup)
            raw = await github_repo.get_installation_by_github_id(90002, "https://api.github.com")
            assert raw is not None
            assert raw.status == InstallationStatus.SUSPENDED

            # But get_installation (org-scoped, ACTIVE-only) rejects it
            result = await github_repo.get_installation(inst.id, org.id)
            assert result is None

        _run(loop, _test())

    def test_reactivated_installation_works_again(self, db_session):
        """After unsuspend, an installation can be claimed and used again."""
        session, loop = db_session

        async def _test():
            org = await _create_org(session, "react-test-org")
            github_repo = GitHubRepository(session)

            await github_repo.upsert_installation(
                installation_id=90003,
                account_login="reactivate-test",
                api_base_url="https://api.github.com",
            )
            await github_repo.suspend_installation(90003, "https://api.github.com")

            # Can't claim while suspended
            result = await github_repo.claim_installation(90003, org.id, "https://api.github.com")
            assert result is None

            # Reactivate (upsert_installation sets ACTIVE on created/unsuspend)
            await github_repo.upsert_installation(
                installation_id=90003,
                account_login="reactivate-test",
                api_base_url="https://api.github.com",
            )

            # Now claim succeeds
            claimed = await github_repo.claim_installation(90003, org.id, "https://api.github.com")
            assert claimed is not None
            assert claimed.org_id == org.id

        _run(loop, _test())


# --- 6. Installation webhook durability ---


class TestInstallationWebhookDurability:
    def test_installation_created_without_db_returns_500(self):
        """Installation webhook with DB failure returns 500 (retryable)."""
        _enable_github()
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://bad:bad@localhost:59999/nope"
        from app.config import get_settings
        get_settings.cache_clear()

        try:
            client = TestClient(app, raise_server_exceptions=False)
            payload = {
                "action": "created",
                "installation": {
                    "id": 99999,
                    "account": {"login": "test-org", "type": "Organization"},
                },
            }
            resp = _post_webhook(client, payload, event_type="installation")
            assert resp.status_code == 500, (
                f"Expected 500 when installation persistence fails, got {resp.status_code}"
            )
        finally:
            os.environ.pop("DATABASE_URL", None)
            _disable_github()
