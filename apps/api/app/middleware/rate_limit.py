"""Rate limiting middleware for the Tracq API.

Uses slowapi backed by Redis for distributed rate limiting.
Different limits for different endpoint categories.
"""

from __future__ import annotations

from fastapi import Request, Response
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.responses import JSONResponse

from app.config import get_settings


def _key_func(request: Request) -> str:
    """Rate limit key: API key if present, otherwise IP address."""
    api_key = request.headers.get("x-api-key", "")
    if api_key:
        return f"apikey:{api_key[:16]}"
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return f"bearer:{auth[7:23]}"
    return f"ip:{get_remote_address(request)}"


settings = get_settings()

limiter = Limiter(
    key_func=_key_func,
    storage_uri=settings.redis_url,
    strategy="fixed-window",
)


def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
) -> Response:
    """Return a proper JSON error on rate limit, not HTML."""
    return JSONResponse(
        status_code=429,
        content={
            "error": {
                "code": "RATE_LIMITED",
                "message": f"Rate limit exceeded: {exc.detail}",
                "retry_after": (
                    str(exc.detail).split(" per ")[1] if " per " in str(exc.detail) else "60s"
                ),
            }
        },
        headers={"Retry-After": "60"},
    )
