"""Feature flags for staged migration.

Simple ENV-based flags that gate new code paths. All default to false
so the legacy behavior is preserved until explicitly opted in.

Stage 1: ENV-based per-deployment.
Stage 2: Will move to OpenFGA/database for per-tenant control.
"""

from __future__ import annotations

from app.config import get_settings


class FeatureFlags:
    """Check whether new architecture paths are enabled."""

    @staticmethod
    def use_temporal_workflow() -> bool:
        """Should suite runs dispatch via Temporal instead of asyncio.create_task?"""
        return get_settings().ff_temporal_workflow

    @staticmethod
    def use_evidence_bundles() -> bool:
        """Should trace ingest produce immutable EvidenceBundle in S3?"""
        return get_settings().ff_evidence_bundles

    @staticmethod
    def use_replay_artifacts() -> bool:
        """Should traceforge produce ReplayArtifact in S3?"""
        return get_settings().ff_replay_artifacts

    @staticmethod
    def use_verifier_registry() -> bool:
        """Should verdict evaluation use the pluggable verifier mesh?"""
        return get_settings().ff_verifier_registry

    @staticmethod
    def use_change_intelligence() -> bool:
        """Should PR webhooks trigger change intelligence workflows?"""
        return get_settings().ff_change_intelligence

    @staticmethod
    def use_github_app() -> bool:
        """Is the GitHub App integration enabled?"""
        return get_settings().ff_github_app

    @staticmethod
    def use_enforcement() -> bool:
        """Is Stage 4A enforcement (block mode) enabled?"""
        return get_settings().ff_enforcement
