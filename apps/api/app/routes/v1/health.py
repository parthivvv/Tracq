"""Health check endpoint.

Checks ALL dependencies: Postgres, Redis, ClickHouse, FalkorDB.
Returns structured response with per-service status and latency.
"""

from __future__ import annotations

import time

import redis.asyncio as aioredis
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.config import get_settings
from app.database import async_session

router = APIRouter(tags=["health"])

_redis_pool: aioredis.Redis | None = None


def _get_redis() -> aioredis.Redis:
    global _redis_pool
    if _redis_pool is None:
        settings = get_settings()
        _redis_pool = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis_pool


class ServiceStatus(BaseModel):
    status: str
    latency_ms: int = 0
    error: str = ""


class HealthResponse(BaseModel):
    status: str
    version: str
    services: dict[str, ServiceStatus]


async def _check_postgres() -> ServiceStatus:
    start = time.monotonic()
    try:
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
        return ServiceStatus(
            status="ok",
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as e:
        return ServiceStatus(
            status="error",
            latency_ms=int((time.monotonic() - start) * 1000),
            error=str(e)[:200],
        )


async def _check_redis() -> ServiceStatus:
    start = time.monotonic()
    try:
        await _get_redis().ping()
        return ServiceStatus(
            status="ok",
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as e:
        return ServiceStatus(
            status="error",
            latency_ms=int((time.monotonic() - start) * 1000),
            error=str(e)[:200],
        )


async def _check_clickhouse() -> ServiceStatus:
    start = time.monotonic()
    try:
        from app.clickhouse import get_clickhouse

        client = get_clickhouse()
        client.query("SELECT 1")
        return ServiceStatus(
            status="ok",
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as e:
        return ServiceStatus(
            status="error",
            latency_ms=int((time.monotonic() - start) * 1000),
            error=str(e)[:200],
        )


async def _check_falkordb() -> ServiceStatus:
    """Check FalkorDB connectivity. Non-critical — degraded if down."""
    start = time.monotonic()
    try:
        import os

        host = os.environ.get("FALKORDB_HOST", "localhost")
        port = int(os.environ.get("FALKORDB_PORT", "6380"))
        r = aioredis.from_url(f"redis://{host}:{port}", decode_responses=True)
        await r.ping()
        await r.aclose()
        return ServiceStatus(
            status="ok",
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as e:
        return ServiceStatus(
            status="degraded",
            latency_ms=int((time.monotonic() - start) * 1000),
            error=str(e)[:200],
        )


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    services = {
        "postgres": await _check_postgres(),
        "redis": await _check_redis(),
        "clickhouse": await _check_clickhouse(),
        "falkordb": await _check_falkordb(),
    }

    critical = ["postgres", "redis", "clickhouse"]
    critical_ok = all(services[s].status == "ok" for s in critical)

    if critical_ok and services["falkordb"].status == "ok":
        overall = "ok"
    elif critical_ok:
        overall = "degraded"
    else:
        overall = "unhealthy"

    return HealthResponse(
        status=overall,
        version="0.1.0",
        services=services,
    )
