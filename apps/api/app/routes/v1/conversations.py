"""Conversation testing API routes.

Multi-turn agent testing with persona simulation, success criteria,
and fault injection.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.exceptions import NotFoundError
from app.middleware.rate_limit import limiter
from app.services.conversations.runner import run_conversation
from app.services.conversations.scenario_generator import (
    generate_conversation_scenarios,
)

logger = logging.getLogger("tracq.conversations")

router = APIRouter(prefix="/conversations", tags=["conversations"])


# --- Request/Response models ---


class CriterionRequest(BaseModel):
    type: str
    tool: str | None = None
    value: float | None = None
    prompt: str | None = None


class FaultScheduleItem(BaseModel):
    turn: int
    tool_name: str
    fault_type: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class CreateScenarioRequest(BaseModel):
    agent_id: UUID
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    agent_endpoint: str
    agent_headers: dict[str, str] = Field(default_factory=dict)
    persona_name: str = "Polite Customer"
    persona_description: str = ""
    criteria: list[CriterionRequest] = Field(default_factory=list)
    fault_schedule: list[FaultScheduleItem] = Field(default_factory=list)
    max_turns: int = 10


class GenerateScenariosRequest(BaseModel):
    description: str = Field(min_length=1)
    agent_id: UUID | None = None
    system_prompt: str = ""
    include_personas: bool = True
    include_adversarial: bool = True
    include_faults: bool = True
    include_input_variations: bool = True
    max_scenarios: int = 30


# --- Routes ---


@router.post("/scenarios", status_code=status.HTTP_201_CREATED)
async def create_scenario(
    payload: CreateScenarioRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Create a conversation test scenario."""
    from app.models.conversation import ConversationScenario

    scenario = ConversationScenario(
        org_id=user.org_id,
        agent_id=payload.agent_id,
        name=payload.name,
        description=payload.description,
        agent_endpoint=payload.agent_endpoint,
        agent_headers=payload.agent_headers,
        persona_name=payload.persona_name,
        persona_description=payload.persona_description,
        criteria=[c.model_dump() for c in payload.criteria],
        fault_schedule=[f.model_dump() for f in payload.fault_schedule],
        max_turns=payload.max_turns,
    )
    db.add(scenario)
    await db.flush()

    return {
        "id": str(scenario.id),
        "name": scenario.name,
        "description": scenario.description,
        "persona_name": scenario.persona_name,
        "max_turns": scenario.max_turns,
        "criteria_count": len(payload.criteria),
    }


@router.get("/scenarios")
async def list_scenarios(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """List all conversation scenarios for the org."""
    from sqlalchemy import select

    from app.models.conversation import ConversationScenario

    result = await db.execute(
        select(ConversationScenario)
        .where(ConversationScenario.org_id == user.org_id)
        .order_by(ConversationScenario.created_at.desc())
    )
    scenarios = list(result.scalars().all())
    return {
        "items": [
            {
                "id": str(s.id),
                "name": s.name,
                "description": s.description[:200],
                "persona_name": s.persona_name,
                "max_turns": s.max_turns,
                "criteria_count": len(s.criteria),
                "created_at": s.created_at.isoformat(),
            }
            for s in scenarios
        ],
    }


@router.post("/scenarios/{scenario_id}/run", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("10/minute")
async def run_scenario(
    request: Request,
    scenario_id: UUID,
    user: CurrentUser = require_minimum_role("MEMBER"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run a conversation scenario. Returns immediately, executes in background."""
    from sqlalchemy import select

    from app.models.conversation import ConversationRun, ConversationScenario

    scenario = (
        await db.execute(
            select(ConversationScenario).where(
                ConversationScenario.id == scenario_id,
                ConversationScenario.org_id == user.org_id,
            )
        )
    ).scalar_one_or_none()

    if not scenario:
        raise NotFoundError("Scenario", str(scenario_id))

    # Create pending run
    run = ConversationRun(
        scenario_id=scenario.id,
        org_id=user.org_id,
    )
    db.add(run)
    await db.flush()

    run_id = str(run.id)

    # Execute in background
    async def _execute():
        try:
            result = await run_conversation(
                agent_endpoint=scenario.agent_endpoint,
                agent_headers=scenario.agent_headers,
                scenario_description=scenario.description,
                persona_name=scenario.persona_name,
                persona_description=scenario.persona_description,
                criteria=scenario.criteria,
                auto_criteria=scenario.auto_criteria,
                max_turns=scenario.max_turns,
                simulator_model=scenario.simulator_model,
            )

            # Update run in DB (sync session for background)
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker

            from app.config import get_settings
            from app.models.conversation import ConversationRunStatus

            settings = get_settings()
            engine = create_engine(settings.database_url_sync, pool_size=1)
            session = sessionmaker(bind=engine)()
            try:
                db_run = session.get(ConversationRun, UUID(run_id))
                if db_run:
                    status_map = {
                        "pass": ConversationRunStatus.PASSED,
                        "fail": ConversationRunStatus.FAILED,
                        "error": ConversationRunStatus.ERROR,
                    }
                    db_run.status = status_map.get(
                        result.final_verdict,
                        ConversationRunStatus.ERROR,
                    )
                    db_run.turns = [t.to_dict() for t in result.turns]
                    db_run.final_verdict = result.final_verdict
                    db_run.final_reasoning = result.final_reasoning
                    db_run.criteria_results = result.criteria_results
                    db_run.total_turns = result.total_turns
                    db_run.total_cost_usd = result.total_cost_usd
                    db_run.total_duration_ms = result.total_duration_ms
                    session.commit()
            finally:
                session.close()
                engine.dispose()

        except Exception:
            logger.exception("Conversation run %s failed", run_id)

    asyncio.create_task(_execute())

    return {
        "run_id": run_id,
        "status": "pending",
        "scenario_name": scenario.name,
        "message": "Conversation test started. Poll GET /conversations/runs/{run_id} for status.",
    }


@router.get("/runs/{run_id}")
async def get_run(
    run_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Get conversation run status and results."""
    from sqlalchemy import select

    from app.models.conversation import ConversationRun

    run = (
        await db.execute(
            select(ConversationRun).where(
                ConversationRun.id == run_id,
                ConversationRun.org_id == user.org_id,
            )
        )
    ).scalar_one_or_none()

    if not run:
        raise NotFoundError("Conversation run", str(run_id))

    return {
        "id": str(run.id),
        "scenario_id": str(run.scenario_id),
        "status": run.status.value,
        "turns": run.turns,
        "final_verdict": run.final_verdict,
        "final_reasoning": run.final_reasoning,
        "criteria_results": run.criteria_results,
        "total_turns": run.total_turns,
        "total_cost_usd": run.total_cost_usd,
        "total_duration_ms": run.total_duration_ms,
        "created_at": run.created_at.isoformat(),
    }


@router.post("/generate-scenarios")
async def generate_scenarios(
    payload: GenerateScenariosRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Auto-generate a matrix of conversation test scenarios.

    If system_prompt is provided, generates domain-specific personas
    using LLM instead of using generic defaults.
    """
    from app.services.conversations.scenario_generator import (
        generate_personas_for_agent,
    )

    custom_personas = None
    if payload.system_prompt:
        custom_personas = await generate_personas_for_agent(
            agent_description=payload.description,
            system_prompt=payload.system_prompt,
        )

    scenarios = generate_conversation_scenarios(
        base_description=payload.description,
        agent_id=payload.agent_id,
        org_id=user.org_id,
        include_personas=payload.include_personas,
        include_adversarial=payload.include_adversarial,
        include_faults=payload.include_faults,
        include_input_variations=payload.include_input_variations,
        max_scenarios=payload.max_scenarios,
        custom_personas=custom_personas,
    )
    return {
        "scenarios": scenarios,
        "count": len(scenarios),
        "personas_source": "agent_specific" if custom_personas else "default",
    }
