"""Shared test fixtures.

Disposes the SQLAlchemy async engine pool between test modules to avoid
asyncpg connection state leaking between tests that use different
event loops (e.g., bootstrap flow tests with manual loops vs TestClient).
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True, scope="module")
def _reset_engine_pool():
    """Dispose the async engine pool before each test module.

    This prevents 'another operation is in progress' errors from
    asyncpg when different test modules share the module-level engine
    but use different event loops.
    """
    yield
    try:
        import asyncio

        from app.database import engine

        loop = asyncio.new_event_loop()
        loop.run_until_complete(engine.dispose())
        loop.close()
    except Exception:
        pass
