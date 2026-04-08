"""Test Plan API — the intelligence layer.

Analyzes an agent from its production traces and generates a
comprehensive, domain-specific test plan. One click to go from
"I have an agent" to "I have 25 test scenarios covering every dimension."
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.middleware.rate_limit import limiter
from app.services.agent_understanding import build_agent_understanding
from app.services.test_plan_generator import generate_test_plan

router = APIRouter(prefix="/test-plans", tags=["test-plans"])


@router.get("/understand/{agent_id}")
async def get_agent_understanding(
    agent_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Get Tracq's understanding of an agent.

    Reads production traces from ClickHouse and builds a structured
    profile: tools, behavior patterns, failure modes, constraints.
    """
    understanding = build_agent_understanding(user.org_id, agent_id)
    return understanding.to_dict()


@router.post("/generate/{agent_id}")
@limiter.limit("5/minute")
async def generate_plan(
    request: Request,
    agent_id: UUID,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Generate a comprehensive test plan for an agent.

    Analyzes the agent's system prompt, tools, behavior patterns,
    and failure modes, then uses LLM to generate domain-specific
    test scenarios covering functional, edge case, adversarial,
    resilience, constraint, and performance dimensions.

    This is the one-click path from "I have an agent" to
    "I have 25 tailored test scenarios."
    """
    understanding = build_agent_understanding(user.org_id, agent_id)

    if understanding.trace_count == 0:
        return {
            "error": "No traces found for this agent. Send some traces first.",
            "agent_id": str(agent_id),
            "trace_count": 0,
        }

    plan = generate_test_plan(understanding)
    return plan.to_dict()
