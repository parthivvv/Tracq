"""Immutable artifact storage backed by S3/MinIO.

Stores evidence bundles and replay artifacts as content-addressed
JSON objects. Once stored, artifacts are never modified or deleted
(except by TTL policy).

Keys are deterministic: evidence/{org_id}/{trace_id}/{sha256}.json
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any
from uuid import UUID

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from app.config import get_settings

logger = logging.getLogger("tracq.artifacts")

_store: ArtifactStore | None = None


class ArtifactStore:
    """Immutable artifact storage for evidence bundles and replay artifacts."""

    def __init__(self) -> None:
        settings = get_settings()
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            config=BotoConfig(signature_version="s3v4"),
            region_name="us-east-1",
        )
        self._bucket = settings.s3_bucket

    def put_evidence_bundle(
        self,
        org_id: UUID,
        trace_id: str,
        bundle: dict[str, Any],
    ) -> tuple[str, str, int]:
        """Store an immutable evidence bundle.

        Returns (s3_key, sha256_hash, size_bytes).
        Content-addressed: same content produces same key.
        """
        payload = json.dumps(bundle, default=str, sort_keys=True)
        sha256 = hashlib.sha256(payload.encode()).hexdigest()
        size = len(payload.encode())
        key = f"evidence/{org_id}/{trace_id}/{sha256}.json"

        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=payload.encode(),
            ContentType="application/json",
            Metadata={"sha256": sha256, "trace_id": trace_id},
        )

        logger.debug("Stored evidence bundle: %s (%d bytes)", key, size)
        return key, sha256, size

    def put_replay_artifact(
        self,
        org_id: UUID,
        artifact_id: UUID,
        artifact: dict[str, Any],
    ) -> tuple[str, str, int]:
        """Store an immutable replay artifact.

        Returns (s3_key, sha256_hash, size_bytes).
        """
        payload = json.dumps(artifact, default=str, sort_keys=True)
        sha256 = hashlib.sha256(payload.encode()).hexdigest()
        size = len(payload.encode())
        key = f"replay/{org_id}/{artifact_id}/{sha256}.json"

        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=payload.encode(),
            ContentType="application/json",
            Metadata={"sha256": sha256, "artifact_id": str(artifact_id)},
        )

        logger.debug("Stored replay artifact: %s (%d bytes)", key, size)
        return key, sha256, size

    def get_artifact(self, key: str) -> dict[str, Any]:
        """Retrieve an artifact by S3 key.

        Raises ClientError if not found.
        """
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        body = response["Body"].read().decode()
        return json.loads(body)

    def ensure_bucket(self) -> None:
        """Create bucket if it doesn't exist. For dev/test setup."""
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            try:
                self._client.create_bucket(Bucket=self._bucket)
                logger.info("Created S3 bucket: %s", self._bucket)
            except ClientError:
                logger.warning("Could not create bucket %s", self._bucket, exc_info=True)


def get_artifact_store() -> ArtifactStore:
    """Singleton artifact store instance."""
    global _store
    if _store is None:
        _store = ArtifactStore()
    return _store
