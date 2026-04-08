from __future__ import annotations

from app.celery import app


@app.task(name="health.ping")
def ping() -> dict[str, str]:
    return {"status": "ok", "worker": "tracq"}
