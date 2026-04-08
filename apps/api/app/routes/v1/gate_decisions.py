"""GateDecision read routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, require_minimum_role
from app.exceptions import NotFoundError
from app.repositories.gate_repo import GateRepository

router = APIRouter(prefix="/gate-decisions", tags=["gate-decisions"])


@router.get("/")
async def list_gate_decisions(
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    repo = GateRepository(db)
    decisions = await repo.list_for_org(user.org_id, limit=limit)
    return {"items": [_gd_response(gd) for gd in decisions]}


@router.get("/{gate_decision_id}")
async def get_gate_decision(
    gate_decision_id: UUID,
    user: CurrentUser = require_minimum_role("VIEWER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = GateRepository(db)
    gd = await repo.get(gate_decision_id, user.org_id)
    if not gd:
        raise NotFoundError("GateDecision", str(gate_decision_id))
    return _gd_response(gd, include_report=True)


def _gd_response(gd: Any, include_report: bool = False) -> dict[str, Any]:
    resp = {
        # --- Core fields (Stage 3) ---
        "id": str(gd.id),
        "org_id": str(gd.org_id),
        "change_set_id": str(gd.change_set_id),
        "run_plan_id": str(gd.run_plan_id) if gd.run_plan_id else None,
        "decision": gd.decision.value if hasattr(gd.decision, "value") else str(gd.decision),
        "confidence": gd.confidence,
        "rationale": gd.rationale,
        "contract_impact": gd.contract_impact,
        "regression_summary": gd.regression_summary,
        "economic_impact": gd.economic_impact,
        "check_run_id": gd.check_run_id,
        "check_run_status": gd.check_run_status,
        "created_at": gd.created_at.isoformat() if gd.created_at else "",
        # --- Enforcement metadata (Stage 4A) ---
        "lifecycle": gd.lifecycle.value if hasattr(gd.lifecycle, "value") else str(gd.lifecycle),
        "block_eligible": gd.block_eligible,
        "compatibility_tier": gd.compatibility_tier.value if hasattr(gd.compatibility_tier, "value") else str(gd.compatibility_tier),
        "policy_version": gd.policy_version,
        "replay_fidelity": gd.replay_fidelity,
        "compatibility_snapshot": gd.compatibility_snapshot,
        "fp_metric_snapshot": gd.fp_metric_snapshot,
    }
    if include_report:
        resp["report_markdown"] = gd.report_markdown
    return resp
