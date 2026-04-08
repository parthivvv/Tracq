"""Worker-specific settings."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Temporal
    temporal_address: str = "localhost:7233"
    task_queue: str = "tracq-suite-runs"
    ci_task_queue: str = "tracq-change-intelligence"
    temporal_namespace: str = "default"

    # Database (sync — workers use sync sessions)
    database_url_sync: str = "postgresql://tracq:tracq_dev@localhost:5432/tracq"

    # ClickHouse
    clickhouse_url: str = "http://tracq:tracq_dev@localhost:8123/tracq"

    # S3
    s3_endpoint: str = "http://localhost:9090"
    s3_access_key: str = "tracq"
    s3_secret_key: str = "tracq_dev"
    s3_bucket: str = "tracq-traces"

    # LLM
    anthropic_api_key: str = ""


@lru_cache
def get_worker_settings() -> WorkerSettings:
    return WorkerSettings()
