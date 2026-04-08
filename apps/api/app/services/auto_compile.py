"""Auto-compile test cases from production failure traces.

Called as a FastAPI background task after every trace ingest.
Deduplicates at two levels (exact trace ID + semantic failure signature within 24h).
Uses sync DB access only — safe for thread pool execution.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.models.test_suite import TestCase, TestCaseSource, TestSuite
from app.services.traceforge import compile_test_from_trace

logger = logging.getLogger(__name__)

_sync_engine = None
_sync_session_factory = None


def _get_sync_session() -> Session:
    global _sync_engine, _sync_session_factory
    if _sync_engine is None:
        settings = get_settings()
        _sync_engine = create_engine(settings.database_url_sync, pool_size=5, max_overflow=2)
        _sync_session_factory = sessionmaker(bind=_sync_engine)
    return _sync_session_factory()


def maybe_auto_compile(
    org_id: UUID,
    agent_id: UUID,
    trace_id: str,
    status: str,
    tool_calls: list[dict],
) -> None:
    """Auto-compile a regression test case from a failure trace.

    Only compiles if:
    1. Trace status is error, OR any tool call returned status >= 400
    2. No existing test case for this exact trace_id
    3. No similar failure signature compiled in the last 24 hours
    """
    is_failure = status != "ok"
    has_tool_errors = any(tc.get("status_code", 200) >= 400 for tc in tool_calls)
    if not is_failure and not has_tool_errors:
        return

    session = _get_sync_session()
    try:
        # Dedup 1: exact trace_id check
        existing = session.execute(
            select(TestCase)
            .join(TestSuite)
            .where(
                TestSuite.org_id == org_id,
                TestSuite.agent_id == agent_id,
                TestCase.source_trace_id == trace_id,
            )
        ).scalar_one_or_none()
        if existing:
            return

        # Compile the trace from ClickHouse
        compiled = compile_test_from_trace(org_id, trace_id)
        if "error" in compiled:
            logger.warning("Auto-compile: trace %s not found in ClickHouse", trace_id)
            return

        # Build failure signature: preserves call order + error codes
        tool_seq = compiled["captured_state"].get("tool_call_sequence", [])
        failed_calls = [
            f"{tc['tool_name']}:{tc.get('expected_status_code', 200)}"
            for tc in tool_seq
            if tc.get("expected_status_code", 200) >= 400
        ]
        sig_key = ":".join(failed_calls) if failed_calls else f"status:{status}"
        failure_sig = hashlib.sha256(f"{agent_id}:{sig_key}".encode()).hexdigest()[:16]

        # Dedup 2: same failure signature within 24h
        cutoff = datetime.now(UTC) - timedelta(hours=24)
        recent = session.execute(
            select(TestCase)
            .join(TestSuite)
            .where(
                TestSuite.org_id == org_id,
                TestSuite.agent_id == agent_id,
                TestCase.created_at >= cutoff,
                TestCase.chaos_config["_failure_sig"].astext == failure_sig,
            )
        ).scalar_one_or_none()
        if recent:
            logger.debug(
                "Auto-compile: skipping trace %s — similar failure compiled within 24h",
                trace_id,
            )
            return

        # Upsert default suite (race-safe with ON CONFLICT)
        session.execute(
            insert(TestSuite)
            .values(
                org_id=org_id,
                agent_id=agent_id,
                name="default",
                description="Auto-generated regression suite",
            )
            .on_conflict_do_nothing(constraint="uq_test_suite_org_agent_name")
        )
        session.flush()

        suite = session.execute(
            select(TestSuite).where(
                TestSuite.org_id == org_id,
                TestSuite.agent_id == agent_id,
                TestSuite.name == "default",
            )
        ).scalar_one()

        # Store failure sig + timestamp in chaos_config for future dedup
        compiled["chaos_config"]["_failure_sig"] = failure_sig
        compiled["chaos_config"]["_auto_compiled_at"] = datetime.now(UTC).isoformat()

        session.add(
            TestCase(
                suite_id=suite.id,
                name=compiled["name"],
                description=compiled["description"],
                source=TestCaseSource.AUTO_FAILURE,
                source_trace_id=trace_id,
                captured_state=compiled["captured_state"],
                assertions=compiled["assertions"],
                chaos_config=compiled["chaos_config"],
            )
        )
        session.commit()
        logger.info(
            "Auto-compiled test case from trace %s for agent %s",
            trace_id,
            agent_id,
        )

        # Create ReplayArtifact in S3 when flag enabled
        from app.feature_flags import FeatureFlags

        if FeatureFlags.use_replay_artifacts():
            try:
                from app.models.replay_artifact import ReplayArtifact, ReplayArtifactStatus
                from app.services.artifact_store import get_artifact_store

                store = get_artifact_store()
                artifact_data = {
                    "version": "1.0",
                    "compiled_at": datetime.now(UTC).isoformat(),
                    "source_trace_id": trace_id,
                    "system_prompt": compiled["captured_state"].get("system_prompt", ""),
                    "tool_definitions": compiled["captured_state"].get("tool_definitions", []),
                    "captured_state": compiled["captured_state"],
                    "assertions": compiled["assertions"],
                    "chaos_config": compiled["chaos_config"],
                }

                import uuid as uuid_mod

                artifact_id = uuid_mod.uuid4()
                s3_key, sha256, size_bytes = store.put_replay_artifact(
                    org_id, artifact_id, artifact_data,
                )

                session.add(
                    ReplayArtifact(
                        id=artifact_id,
                        org_id=org_id,
                        agent_id=agent_id,
                        s3_key=s3_key,
                        sha256=sha256,
                        size_bytes=size_bytes,
                        status=ReplayArtifactStatus.COMPILED,
                        manifest={
                            "source_trace_id": trace_id,
                            "assertion_count": len(compiled["assertions"]),
                            "chaos_profile": compiled["chaos_config"].get("profile", ""),
                        },
                    )
                )
                session.commit()
                logger.debug("ReplayArtifact created for trace %s", trace_id)
            except Exception:
                logger.warning(
                    "ReplayArtifact creation failed for trace %s",
                    trace_id,
                    exc_info=True,
                )

    except Exception:
        session.rollback()
        logger.exception("Auto-compile failed for trace %s", trace_id)
    finally:
        session.close()
