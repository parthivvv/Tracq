from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.clickhouse import init_clickhouse_schema
from app.config import get_settings
from app.database import engine
from app.services.artifact_store import get_artifact_store
from app.middleware.error_handler import ErrorHandlerMiddleware, RequestSizeLimitMiddleware
from app.middleware.rate_limit import limiter, rate_limit_exceeded_handler
from app.routes.v1 import api_router

logger = logging.getLogger("tracq.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    try:
        init_clickhouse_schema()
        logger.info("ClickHouse schema initialized")
    except Exception:
        logger.warning("ClickHouse init failed — will retry on first use", exc_info=True)

    try:
        get_artifact_store().ensure_bucket()
        logger.info("S3 bucket verified")
    except Exception:
        logger.warning("S3 bucket init failed — will retry on first use", exc_info=True)

    yield
    await engine.dispose()
    logger.info("API shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Tracq API",
        description="QA Platform for AI Agents",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    # Rate limiting
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

    # Middleware stack (order matters — outermost first)
    app.add_middleware(ErrorHandlerMiddleware)
    app.add_middleware(RequestSizeLimitMiddleware, max_size_mb=10.0)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    return app


app = create_app()
