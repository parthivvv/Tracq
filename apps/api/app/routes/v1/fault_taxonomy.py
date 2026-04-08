from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, get_current_user
from app.services.fault_taxonomy import get_fault_taxonomy

router = APIRouter(prefix="/fault-taxonomy", tags=["fault-taxonomy"])


@router.get("/{agent_id}")
async def get_agent_fault_taxonomy(
    agent_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Get production failure patterns for an agent from ClickHouse.

    Returns per-tool fault types with frequencies and parameters,
    derived deterministically from actual error data.
    """
    taxonomy = get_fault_taxonomy(user.org_id, agent_id)
    total_faults = sum(sum(f["frequency"] for f in faults) for faults in taxonomy.values())
    return {
        "agent_id": str(agent_id),
        "tools_with_errors": len(taxonomy),
        "total_fault_observations": total_faults,
        "taxonomy": taxonomy,
    }
