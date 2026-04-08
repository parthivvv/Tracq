"""Change intelligence activities — sync Temporal work units.

Each activity is a regular `def` function (NOT async). Temporal runs
sync activities in a thread pool executor to avoid blocking the
worker event loop.

Activities handle:
1. Loading ChangeSet context and fetching PR files from GitHub
2. Classifying files and persisting classifications
3. Building and persisting the RunPlan
4. Creating pending TestRun rows for planned suites
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from temporalio import activity

from tracq_worker.config import get_worker_settings

logger = logging.getLogger("tracq.worker.ci_activities")

_engine = None
_session_factory = None


def _get_session() -> Session:
    """Get a sync DB session for CI activities."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_worker_settings()
        _engine = create_engine(settings.database_url_sync, pool_size=5, max_overflow=2)
        _session_factory = sessionmaker(bind=_engine)
    return _session_factory()


@activity.defn
def load_change_set_context(change_set_id: str) -> dict[str, Any] | None:
    """Load ChangeSet + installation context needed for classification.

    Returns None if the ChangeSet or installation cannot be found or
    the installation is not ACTIVE.
    """
    from app.models.change_set import ChangeSet
    from app.models.github_installation import GitHubInstallation, InstallationStatus

    session = _get_session()
    try:
        cs = session.get(ChangeSet, UUID(change_set_id))
        if not cs:
            logger.error("ChangeSet %s not found", change_set_id)
            return None

        inst = session.execute(
            select(GitHubInstallation).where(
                GitHubInstallation.id == cs.installation_id,
                GitHubInstallation.org_id == cs.org_id,
                GitHubInstallation.status == InstallationStatus.ACTIVE,
            )
        ).scalar_one_or_none()

        if not inst:
            logger.error(
                "Installation %s not found or not ACTIVE for ChangeSet %s",
                cs.installation_id, change_set_id,
            )
            return None

        return {
            "change_set_id": str(cs.id),
            "org_id": str(cs.org_id),
            "installation_id": str(cs.installation_id),
            "installation_github_id": inst.installation_id,
            "api_base_url": inst.api_base_url,
            "repo_owner": cs.repo_owner,
            "repo_name": cs.repo_name,
            "repo_full_name": cs.repo_full_name,
            "pr_number": cs.pr_number,
            "head_sha": cs.head_sha,
        }
    finally:
        session.close()


@activity.defn
def fetch_and_classify_pr_files(context: dict[str, Any]) -> dict[str, Any]:
    """Fetch PR files from GitHub, classify them, and map to agents.

    Returns classification summary, file rows for persistence, and
    affected agent IDs.
    """
    from app.models.github_installation import AgentRepoBinding
    from app.services.change_intelligence.agent_mapper import (
        get_affected_agent_ids,
        map_files_to_agents,
    )
    from app.services.change_intelligence.diff_classifier import (
        classify_files,
        summarize_classifications,
    )
    from app.services.github.api_client import GitHubAPIClient

    # Fetch PR files from GitHub
    client = GitHubAPIClient(
        installation_id=context["installation_github_id"],
        api_base_url=context["api_base_url"],
    )
    raw_files = client.get_pull_request_files_sync(
        context["repo_owner"],
        context["repo_name"],
        context["pr_number"],
    )

    # Classify
    file_infos = [
        {
            "file_path": f.get("filename", ""),
            "change_type": f.get("status", "modified"),
            "patch_preview": (f.get("patch", "") or "")[:5000],
        }
        for f in raw_files
    ]
    classifications = classify_files(file_infos)
    summary = summarize_classifications(classifications)

    # Load bindings and map agents
    session = _get_session()
    try:
        result = session.execute(
            select(AgentRepoBinding).where(
                AgentRepoBinding.org_id == UUID(context["org_id"]),
                AgentRepoBinding.installation_id == UUID(context["installation_id"]),
                AgentRepoBinding.repo_full_name == context["repo_full_name"],
                AgentRepoBinding.active.is_(True),
            )
        )
        bindings = list(result.scalars().all())
    finally:
        session.close()

    file_to_agents = map_files_to_agents(classifications, bindings)
    affected_agent_ids = get_affected_agent_ids(classifications, bindings)

    # Build file rows for persistence
    file_rows = [
        {
            "file_path": fc.file_path,
            "change_type": fc.change_type,
            "patch_preview": next(
                (fi.get("patch_preview", "")
                 for fi in file_infos
                 if fi["file_path"] == fc.file_path),
                "",
            ),
            "categories": fc.categories,
            "matched_agent_ids": file_to_agents.get(fc.file_path, []),
        }
        for fc in classifications
    ]

    summary["affected_agent_ids"] = affected_agent_ids

    return {
        "summary": summary,
        "file_rows": file_rows,
        "affected_agent_ids": affected_agent_ids,
    }


@activity.defn
def persist_classification(
    change_set_id: str,
    file_rows: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    """Persist ChangeSetFile rows and classification summary.

    Sets ChangeSet.status to CLASSIFIED.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.models.change_set import ChangeSet, ChangeSetFile, ChangeSetStatus

    session = _get_session()
    try:
        cs = session.get(ChangeSet, UUID(change_set_id))
        if not cs:
            raise RuntimeError(f"ChangeSet {change_set_id} not found")

        # Upsert file rows (safe for retries)
        for f in file_rows:
            stmt = pg_insert(ChangeSetFile).values(
                change_set_id=UUID(change_set_id),
                file_path=f["file_path"],
                change_type=f.get("change_type", "modified"),
                patch_preview=f.get("patch_preview", "")[:5000],
                categories=f.get("categories", []),
                matched_agent_ids=f.get("matched_agent_ids", []),
            ).on_conflict_do_update(
                constraint="uq_change_set_file_path",
                set_={
                    "change_type": f.get("change_type", "modified"),
                    "patch_preview": f.get("patch_preview", "")[:5000],
                    "categories": f.get("categories", []),
                    "matched_agent_ids": f.get("matched_agent_ids", []),
                },
            )
            session.execute(stmt)

        cs.classification_summary = summary
        cs.status = ChangeSetStatus.CLASSIFIED
        session.commit()

        logger.info(
            "Classified ChangeSet %s: %d files",
            change_set_id, len(file_rows),
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def build_and_persist_run_plan(
    change_set_id: str,
    org_id: str,
    affected_agent_ids: list[str],
    classification_summary: dict[str, Any],
) -> dict[str, Any]:
    """Build a RunPlan from classification results and persist it.

    IDEMPOTENT: If a RunPlan already exists for this change_set_id,
    returns the existing plan instead of creating a duplicate.
    Safe for Temporal retries.

    Returns plan metadata including the plan_id and planned items
    with suite_id/agent_id for TestRun creation.
    """
    from app.models.run_plan import RunPlan, RunPlanItem, RunPlanStatus
    from app.models.test_suite import TestCase, TestSuite
    from app.services.change_intelligence.run_plan_builder import (
        SuiteInventoryItem,
        build_run_plan,
    )

    session = _get_session()
    try:
        # Idempotency check: return existing plan if one exists for this ChangeSet
        existing = session.execute(
            select(RunPlan).where(
                RunPlan.change_set_id == UUID(change_set_id),
            ).order_by(RunPlan.created_at.desc()).limit(1)
        ).scalar_one_or_none()

        if existing:
            # Reload items and compute real case counts from DB so that
            # downstream create_test_runs_for_plan gets correct total_cases.
            items = list(
                session.execute(
                    select(RunPlanItem).where(
                        RunPlanItem.run_plan_id == existing.id,
                    )
                ).scalars().all()
            )
            item_data = []
            for it in items:
                case_count = len(list(
                    session.execute(
                        select(TestCase.id).where(TestCase.suite_id == it.suite_id)
                    ).scalars().all()
                ))
                item_data.append({
                    "suite_id": str(it.suite_id),
                    "agent_id": str(it.agent_id) if it.agent_id else "",
                    "case_count": case_count,
                })
            logger.info(
                "RunPlan %s already exists for ChangeSet %s (idempotent retry)",
                existing.id, change_set_id,
            )
            return {
                "plan_id": str(existing.id),
                "total_suites": existing.total_suites,
                "total_cases": existing.total_cases,
                "confidence": existing.confidence,
                "blast_radius": existing.blast_radius,
                "items": item_data,
            }

        # Build suite inventory for affected agents
        inventory: list[SuiteInventoryItem] = []
        for agent_id in affected_agent_ids:
            suites = list(
                session.execute(
                    select(TestSuite).where(
                        TestSuite.org_id == UUID(org_id),
                        TestSuite.agent_id == UUID(agent_id),
                    )
                ).scalars().all()
            )
            for suite in suites:
                cases = list(
                    session.execute(
                        select(TestCase.id).where(TestCase.suite_id == suite.id)
                    ).scalars().all()
                )
                inventory.append(SuiteInventoryItem(
                    suite_id=str(suite.id),
                    agent_id=str(suite.agent_id),
                    suite_name=suite.name,
                    case_count=len(cases),
                ))

        # Build the plan (pure function)
        draft = build_run_plan(
            affected_agent_ids=affected_agent_ids,
            suite_inventory=inventory,
            classification_summary=classification_summary,
        )

        # Persist RunPlan with APPROVED status — the plan is built and
        # ready for dispatch. DRAFT→APPROVED happens atomically here;
        # APPROVED→DISPATCHED happens in create_test_runs_for_plan.
        plan = RunPlan(
            org_id=UUID(org_id),
            change_set_id=UUID(change_set_id),
            mode=draft.mode,
            status=RunPlanStatus.APPROVED,
            affected_agent_ids=draft.affected_agent_ids,
            total_suites=draft.total_suites,
            total_cases=draft.total_cases,
            confidence=draft.confidence,
            blast_radius=draft.blast_radius,
            rationale=draft.rationale,
        )
        session.add(plan)
        session.flush()

        # Persist RunPlanItems
        item_data: list[dict[str, Any]] = []
        for di in draft.items:
            item = RunPlanItem(
                run_plan_id=plan.id,
                suite_id=UUID(di.suite_id),
                case_ids=di.case_ids,
                selection_reason=di.selection_reason,
                triggered_by_categories=di.triggered_by_categories,
                priority=di.priority,
                agent_id=UUID(di.agent_id),
            )
            session.add(item)
            item_data.append({
                "suite_id": di.suite_id,
                "agent_id": di.agent_id,
                "case_count": next(
                    (inv.case_count for inv in inventory if inv.suite_id == di.suite_id),
                    0,
                ),
            })

        session.commit()

        logger.info(
            "Built RunPlan %s for ChangeSet %s: %d suites, %d cases",
            plan.id, change_set_id, draft.total_suites, draft.total_cases,
        )

        return {
            "plan_id": str(plan.id),
            "total_suites": draft.total_suites,
            "total_cases": draft.total_cases,
            "confidence": draft.confidence,
            "blast_radius": draft.blast_radius,
            "items": item_data,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def create_test_runs_for_plan(
    plan_id: str,
    org_id: str,
    items: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Create pending TestRun rows for each planned suite.

    IDEMPOTENT: If the RunPlan already has test_run_ids populated,
    returns the existing runs instead of creating duplicates.
    Safe for Temporal retries.

    Returns list of {run_id, suite_id} in stable order.
    """
    from app.models.run_plan import RunPlan, RunPlanStatus
    from app.models.test_suite import TestRun

    session = _get_session()
    try:
        # Idempotency check: if plan already has test_run_ids, return them
        plan = session.get(RunPlan, UUID(plan_id))
        if plan and plan.test_run_ids:
            logger.info(
                "RunPlan %s already has %d TestRun(s) (idempotent retry)",
                plan_id, len(plan.test_run_ids),
            )
            runs: list[dict[str, str]] = []
            for run_id_str in plan.test_run_ids:
                run = session.get(TestRun, UUID(run_id_str))
                if run:
                    runs.append({
                        "run_id": str(run.id),
                        "suite_id": str(run.suite_id),
                    })
            return runs

        # Create new TestRun rows
        runs = []
        for item in items:
            run = TestRun(
                suite_id=UUID(item["suite_id"]),
                org_id=UUID(org_id),
                trigger="change_intelligence",
                total_cases=item.get("case_count", 0),
            )
            session.add(run)
            session.flush()
            runs.append({
                "run_id": str(run.id),
                "suite_id": item["suite_id"],
            })

        # Update RunPlan with test_run_ids and DISPATCHED status
        if plan:
            plan.test_run_ids = [r["run_id"] for r in runs]
            plan.status = RunPlanStatus.DISPATCHED

        session.commit()

        logger.info(
            "Created %d TestRun(s) for RunPlan %s",
            len(runs), plan_id,
        )
        return runs
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def finalize_run_plan(
    plan_id: str,
    change_set_id: str,
    status: str,
    error_message: str = "",
) -> None:
    """Finalize RunPlan and ChangeSet statuses.

    Called after child suite workflows complete (or on error).
    """
    from app.models.change_set import ChangeSet, ChangeSetStatus
    from app.models.run_plan import RunPlan, RunPlanStatus

    session = _get_session()
    try:
        plan = session.get(RunPlan, UUID(plan_id))
        cs = session.get(ChangeSet, UUID(change_set_id))

        if plan:
            plan.status = RunPlanStatus(status)

        if cs:
            if status == "failed":
                cs.status = ChangeSetStatus.ERRORED
                if error_message:
                    cs.error_message = error_message
            else:
                cs.status = ChangeSetStatus.PLANNED

        session.commit()

        logger.info(
            "Finalized RunPlan %s -> %s, ChangeSet %s -> %s",
            plan_id, status,
            change_set_id, "errored" if status == "failed" else "planned",
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def set_run_plan_workflow_id(
    plan_id: str,
    workflow_id: str,
) -> None:
    """Set the Temporal workflow_id on a RunPlan for observability."""
    from app.models.run_plan import RunPlan

    session = _get_session()
    try:
        plan = session.get(RunPlan, UUID(plan_id))
        if plan:
            plan.workflow_id = workflow_id
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def mark_change_set_errored(
    change_set_id: str,
    error_message: str,
) -> None:
    """Mark a ChangeSet as errored (no plan was created yet)."""
    from app.models.change_set import ChangeSet, ChangeSetStatus

    session = _get_session()
    try:
        cs = session.get(ChangeSet, UUID(change_set_id))
        if cs:
            cs.status = ChangeSetStatus.ERRORED
            cs.error_message = error_message[:1000]
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def mark_change_set_decided(change_set_id: str) -> None:
    """Mark a ChangeSet as DECIDED after gate decision is persisted."""
    from app.models.change_set import ChangeSet, ChangeSetStatus

    session = _get_session()
    try:
        cs = session.get(ChangeSet, UUID(change_set_id))
        if cs:
            cs.status = ChangeSetStatus.DECIDED
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def build_gate_decision_activity(
    classification_summary: dict[str, Any],
    plan_snapshot: dict[str, Any],
    run_results_dict: dict[str, Any],
) -> dict[str, Any]:
    """Activity wrapper around the pure gate engine + report renderer.

    Runs the pure functions and returns a serializable dict.
    """
    from app.services.change_intelligence.gate_engine import (
        GateDecisionDraft,
        RunResultSummary,
        build_gate_decision,
    )
    from app.services.change_intelligence.report_renderer import render_gate_report

    run_results = RunResultSummary(
        total_runs=run_results_dict.get("total_runs", 0),
        passed_runs=run_results_dict.get("passed_runs", 0),
        failed_runs=run_results_dict.get("failed_runs", 0),
        error_runs=run_results_dict.get("error_runs", 0),
        run_details=run_results_dict.get("run_details", []),
    )

    draft = build_gate_decision(
        classification_summary=classification_summary,
        plan_snapshot=plan_snapshot,
        run_results=run_results,
    )

    report_md = render_gate_report(
        draft=draft,
        classification_summary=classification_summary,
        plan_snapshot=plan_snapshot,
    )

    return {
        "decision": draft.decision,
        "confidence": draft.confidence,
        "rationale": draft.rationale,
        "contract_impact": draft.contract_impact,
        "regression_summary": draft.regression_summary,
        "economic_impact": draft.economic_impact,
        "report_markdown": report_md,
    }


# --- Checkpoint 4: Gate decision, GitHub Check, Issue/Cluster ---


@activity.defn
def persist_gate_decision(
    change_set_id: str,
    org_id: str,
    plan_id: str,
    decision_data: dict[str, Any],
) -> str:
    """Persist a GateDecision row.

    IDEMPOTENT: If a GateDecision already exists for this change_set_id
    and plan_id, updates it instead of creating a duplicate.

    Returns the gate_decision_id.
    """
    from app.models.gate_decision import GateDecision, GateVerdict

    session = _get_session()
    try:
        # Idempotency: check for existing decision on this change_set
        existing = session.execute(
            select(GateDecision).where(
                GateDecision.change_set_id == UUID(change_set_id),
            ).order_by(GateDecision.created_at.desc()).limit(1)
        ).scalar_one_or_none()

        if existing:
            existing.decision = GateVerdict(decision_data["decision"])
            existing.confidence = decision_data.get("confidence", 0.0)
            existing.rationale = decision_data.get("rationale", "")
            existing.contract_impact = decision_data.get("contract_impact", {})
            existing.regression_summary = decision_data.get("regression_summary", {})
            existing.economic_impact = decision_data.get("economic_impact", {})
            existing.report_markdown = decision_data.get("report_markdown", "")
            session.commit()
            logger.info("Updated existing GateDecision %s for ChangeSet %s", existing.id, change_set_id)
            return str(existing.id)

        gd = GateDecision(
            org_id=UUID(org_id),
            change_set_id=UUID(change_set_id),
            run_plan_id=UUID(plan_id) if plan_id else None,
            decision=GateVerdict(decision_data["decision"]),
            confidence=decision_data.get("confidence", 0.0),
            rationale=decision_data.get("rationale", ""),
            contract_impact=decision_data.get("contract_impact", {}),
            regression_summary=decision_data.get("regression_summary", {}),
            economic_impact=decision_data.get("economic_impact", {}),
            report_markdown=decision_data.get("report_markdown", ""),
        )
        session.add(gd)
        session.flush()
        gate_id = str(gd.id)
        session.commit()

        logger.info("Persisted GateDecision %s (%s) for ChangeSet %s", gate_id, decision_data["decision"], change_set_id)

        # Publish live event after commit
        try:
            from app.services.live_activity import build_event, publish_live_event_sync
            verdict = decision_data["decision"]
            severity = "error" if verdict in ("warn", "manual_review", "block") else "info"
            event = build_event(
                type="gate_decision_created",
                org_id=org_id,
                entity_kind="gate_decision",
                entity_id=gate_id,
                title=f"Gate: {verdict}",
                summary=decision_data.get("rationale", "")[:100],
                status=verdict,
                severity=severity,
                change_set_id=change_set_id,
                gate_decision_id=gate_id,
            )
            publish_live_event_sync(event)
        except Exception:
            pass
        return gate_id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@activity.defn
def publish_gate_check(
    change_set_id: str,
    gate_decision_id: str,
    decision_data: dict[str, Any],
) -> None:
    """Post a GitHub Check Run for the gate decision.

    Stage 3 warn-mode: all conclusions are non-blocking (success or neutral).
    """
    from app.models.change_set import ChangeSet
    from app.models.gate_decision import GateDecision
    from app.models.github_installation import GitHubInstallation, InstallationStatus
    from app.services.github.api_client import GitHubAPIClient
    from app.services.github.checks import (
        VERDICT_TO_CONCLUSION,
        create_check_run_sync,
        update_check_run_sync,
    )
    from app.services.change_intelligence.report_renderer import (
        render_check_summary,
        render_check_title,
    )
    from app.services.change_intelligence.gate_engine import GateDecisionDraft

    session = _get_session()
    try:
        cs = session.get(ChangeSet, UUID(change_set_id))
        if not cs:
            logger.warning("ChangeSet %s not found for check posting", change_set_id)
            return

        inst = session.execute(
            select(GitHubInstallation).where(
                GitHubInstallation.id == cs.installation_id,
                GitHubInstallation.status == InstallationStatus.ACTIVE,
            )
        ).scalar_one_or_none()

        if not inst:
            logger.warning("Installation not ACTIVE for ChangeSet %s, skipping check", change_set_id)
            return

        client = GitHubAPIClient(
            installation_id=inst.installation_id,
            api_base_url=inst.api_base_url,
        )

        verdict = decision_data["decision"]
        conclusion = VERDICT_TO_CONCLUSION.get(verdict, "neutral")
        report_md = decision_data.get("report_markdown", "")

        draft = GateDecisionDraft(
            decision=verdict,
            confidence=decision_data.get("confidence", 0.0),
            rationale=decision_data.get("rationale", ""),
            regression_summary=decision_data.get("regression_summary", {}),
        )

        title = render_check_title(draft)
        summary = render_check_summary(draft)
        text = report_md[:65535]  # GitHub limit

        # IDEMPOTENT CHECK POSTING
        #
        # The check_run_status field on GateDecision doubles as a state
        # machine for the posting lifecycle:
        #   "" (empty)        → no attempt yet
        #   "posting"         → GitHub create call in flight (commit before API)
        #   "queued"/"completed" → check_run_id is valid
        #
        # Three retry scenarios:
        # A) check_run_id is set → reuse it (update to completed)
        # B) check_run_status == "posting" but check_run_id is null →
        #    previous attempt committed the marker but crashed before
        #    or during the GitHub API call. We cannot know if GitHub
        #    created a check or not. Skip creation to avoid duplicates.
        #    The worst case is one orphaned "queued" check on the SHA;
        #    the best case is no check was created and this PR has no
        #    Tracq check at all. Both are acceptable in warn-mode.
        # C) check_run_status is empty → first attempt, proceed normally.
        #
        gd = session.get(GateDecision, UUID(gate_decision_id))
        check_run_id = gd.check_run_id if gd else None
        posting_status = gd.check_run_status if gd else ""

        if check_run_id:
            # Scenario A: check exists, just update it
            logger.info(
                "Check run %d already exists for gate %s (idempotent retry)",
                check_run_id, gate_decision_id,
            )
        elif posting_status == "posting":
            # Scenario B: previous attempt started but didn't finish.
            # Cannot safely create another check — would duplicate.
            logger.warning(
                "Check posting was in-flight for gate %s but check_run_id "
                "is missing. Skipping to avoid duplicate. This PR may lack "
                "a Tracq check run.",
                gate_decision_id,
            )
            return
        else:
            # Scenario C: first attempt.
            # 1. Commit "posting" marker BEFORE calling GitHub.
            if gd:
                gd.check_run_status = "posting"
            session.commit()

            # 2. Call GitHub to create the check.
            check_result = create_check_run_sync(
                client, cs.repo_owner, cs.repo_name, cs.head_sha,
            )
            check_run_id = check_result.get("id")
            if not check_run_id:
                logger.error("No check_run_id returned for ChangeSet %s", change_set_id)
                return

            # 3. Persist the real check_run_id so retries land in scenario A.
            if gd:
                gd.check_run_id = check_run_id
                gd.check_run_status = "queued"
            session.commit()

        # Complete the check run. This is idempotent — updating an
        # already-completed check to the same conclusion is a no-op
        # on GitHub's side.
        update_check_run_sync(
            client, cs.repo_owner, cs.repo_name, check_run_id,
            status="completed",
            conclusion=conclusion,
            title=title,
            summary=summary,
            text=text,
        )

        if gd and gd.check_run_status != conclusion:
            gd.check_run_status = conclusion
            session.commit()

        logger.info("Published check run %d (%s) for ChangeSet %s", check_run_id, conclusion, change_set_id)
    except Exception:
        session.rollback()
        logger.exception("Failed to publish check for ChangeSet %s", change_set_id)
        # Don't re-raise — check posting failure should not fail the workflow
    finally:
        session.close()


@activity.defn
def upsert_gate_issue_records(
    org_id: str,
    change_set_id: str,
    decision_data: dict[str, Any],
    plan_snapshot: dict[str, Any],
    classification_summary: dict[str, Any],
) -> list[str]:
    """Upsert Issue and Cluster records for WARN and MANUAL_REVIEW outcomes.

    Returns list of created/updated issue IDs.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy import case as sa_case, cast
    from sqlalchemy.dialects.postgresql import JSONB as JSONB_TYPE

    from app.models.issue import (
        Cluster, ClusterStatus, Issue, IssueSeverity, IssueStatus,
    )
    from app.services.change_intelligence.issue_fingerprinter import (
        build_evidence_summary,
        compute_cluster_fingerprint,
        compute_issue_fingerprint,
        compute_issue_severity,
        compute_issue_title,
    )

    verdict = decision_data["decision"]
    if verdict not in ("warn", "manual_review"):
        return []

    top_categories = classification_summary.get("top_categories", [])
    affected_agent_ids = plan_snapshot.get("affected_agent_ids", [])
    regression = decision_data.get("regression_summary", {})
    failing_suite_ids = regression.get("failing_suite_ids", [])
    test_run_ids = plan_snapshot.get("test_run_ids", [])

    issue_fp = compute_issue_fingerprint(verdict, affected_agent_ids, top_categories, failing_suite_ids)
    cluster_fp = compute_cluster_fingerprint(affected_agent_ids, top_categories)
    severity = compute_issue_severity(verdict, top_categories, regression.get("failed_runs", 0), regression.get("error_runs", 0))
    title = compute_issue_title(verdict, top_categories, len(affected_agent_ids), regression.get("failed_runs", 0))
    evidence = build_evidence_summary(verdict, classification_summary, regression, change_set_id)

    session = _get_session()
    try:
        # IDEMPOTENCY CHECK: If an issue with this fingerprint already has
        # this change_set_id linked, this is a Temporal retry — return the
        # existing issue without incrementing counts or concatenating IDs.
        from sqlalchemy import func as sa_func
        from sqlalchemy.types import Boolean as SA_Boolean

        existing_issue = session.execute(
            select(Issue).where(
                Issue.org_id == UUID(org_id),
                Issue.fingerprint == issue_fp,
            )
        ).scalar_one_or_none()

        if existing_issue:
            linked_cs_ids = existing_issue.linked_change_set_ids or []
            if change_set_id in linked_cs_ids:
                logger.info(
                    "Issue %s already linked to ChangeSet %s (idempotent retry)",
                    existing_issue.id, change_set_id,
                )
                return [str(existing_issue.id)]

        # First occurrence for this change_set_id — do the real upsert
        issue_values = {
            "org_id": UUID(org_id),
            "fingerprint": issue_fp,
            "title": title,
            "severity": severity,
            "affected_agent_ids": affected_agent_ids,
            "linked_change_set_ids": [change_set_id],
            "linked_run_ids": test_run_ids,
            "evidence_summary": evidence,
        }

        issue_stmt = pg_insert(Issue).values(**issue_values).on_conflict_do_update(
            constraint="uq_issue_org_fingerprint",
            set_={
                "occurrence_count": Issue.occurrence_count + 1,
                "evidence_summary": evidence,
                "status": sa_case(
                    (Issue.status == IssueStatus.RESOLVED, IssueStatus.OPEN),
                    else_=Issue.status,
                ),
                "linked_change_set_ids": Issue.linked_change_set_ids.concat(
                    cast([change_set_id], JSONB_TYPE)
                ),
                "linked_run_ids": Issue.linked_run_ids.concat(
                    cast(test_run_ids, JSONB_TYPE)
                ) if test_run_ids else Issue.linked_run_ids,
            },
        ).returning(Issue.id)

        issue_result = session.execute(issue_stmt)
        issue_id = str(issue_result.scalar_one())

        # Upsert cluster
        cluster_values = {
            "org_id": UUID(org_id),
            "fingerprint": cluster_fp,
            "title": f"Cluster: {title}",
            "affected_agent_ids": affected_agent_ids,
            "issue_count": 1,
        }

        cluster_stmt = pg_insert(Cluster).values(**cluster_values).on_conflict_do_update(
            constraint="uq_cluster_org_fingerprint",
            set_={
                "issue_count": Cluster.issue_count + 1,
                "status": sa_case(
                    (Cluster.status.in_([ClusterStatus.RETIRED, ClusterStatus.MERGED]),
                     ClusterStatus.ACTIVE),
                    else_=Cluster.status,
                ),
            },
        ).returning(Cluster.id)

        cluster_result = session.execute(cluster_stmt)
        cluster_id = str(cluster_result.scalar_one())

        # Link issue to cluster
        issue_obj = session.get(Issue, UUID(issue_id))
        if issue_obj:
            issue_obj.cluster_id = UUID(cluster_id)

        session.commit()

        logger.info(
            "Upserted Issue %s (cluster %s) for ChangeSet %s",
            issue_id, cluster_id, change_set_id,
        )

        # Publish live event
        try:
            from app.services.live_activity import build_event, publish_live_event_sync
            event = build_event(
                type="issue_upserted",
                org_id=org_id,
                entity_kind="issue",
                entity_id=issue_id,
                title=title,
                summary=f"severity={severity}",
                status="open",
                severity="warning" if severity in ("high", "critical") else "info",
                change_set_id=change_set_id,
                issue_id=issue_id,
            )
            publish_live_event_sync(event)
        except Exception:
            pass

        return [issue_id]
    except Exception:
        session.rollback()
        logger.exception("Failed to upsert issue records for ChangeSet %s", change_set_id)
        return []
    finally:
        session.close()
