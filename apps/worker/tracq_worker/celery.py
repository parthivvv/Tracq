from __future__ import annotations

import os

from celery import Celery
from dotenv import load_dotenv

load_dotenv()

redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

app = Celery(
    "tracq",
    broker=redis_url,
    backend=redis_url,
    include=[
        "tracq_worker.tasks.health",
    ],
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,  # 5 min hard limit
    task_soft_time_limit=270,  # 4.5 min soft limit
    worker_prefetch_multiplier=1,  # Fair scheduling for long tasks
    worker_max_tasks_per_child=100,  # Prevent memory leaks
)
