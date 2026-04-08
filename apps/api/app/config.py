from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    database_url: str = "postgresql+asyncpg://tracq:tracq_dev@localhost:5432/tracq"
    database_url_sync: str = "postgresql://tracq:tracq_dev@localhost:5432/tracq"

    # ClickHouse
    clickhouse_url: str = "http://tracq:tracq_dev@localhost:8123/tracq"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # S3
    s3_endpoint: str = "http://localhost:9090"
    s3_access_key: str = "tracq"
    s3_secret_key: str = "tracq_dev"
    s3_bucket: str = "tracq-traces"

    # Auth
    jwt_secret: str = "dev-secret-change-in-production-minimum-32-chars"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60 * 24 * 7  # 7 days

    # Temporal
    temporal_address: str = "localhost:7233"
    temporal_task_queue: str = "tracq-suite-runs"
    temporal_ci_task_queue: str = "tracq-change-intelligence"

    # GitHub App
    github_app_id: str = ""
    github_app_private_key: str = ""  # PEM-encoded RS256 private key
    github_webhook_secret: str = ""
    github_api_base_url: str = "https://api.github.com"

    # Feature flags (all default OFF)
    ff_temporal_workflow: bool = False
    ff_evidence_bundles: bool = False
    ff_replay_artifacts: bool = False
    ff_verifier_registry: bool = False
    ff_change_intelligence: bool = False
    ff_github_app: bool = False
    ff_enforcement: bool = False

    # Stage 4A enforcement policy thresholds (conservative defaults)
    enforcement_min_sample_size: int = 50
    enforcement_max_fp_rate: float = 0.01  # 1%
    enforcement_metric_freshness_hours: int = 168  # 7 days
    enforcement_policy_version: str = "4a-v1"

    # App
    debug: bool = True
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:3001"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
