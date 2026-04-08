from __future__ import annotations

import os
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.dependencies import CurrentUser, get_current_user, require_minimum_role
from app.middleware.rate_limit import limiter
from app.services.simulation.assertion_engine import evaluate_batch, evaluate_simulation
from app.services.simulation.engine import run_simulation
from app.services.simulation.scenario_generator import (
    generate_from_world_model,
    generate_static_scenarios,
)
from app.services.simulation.types import (
    AgentContext,
    FaultSpec,
    FaultType,
    SimulationConfig,
)

router = APIRouter(prefix="/simulate", tags=["simulation"])


class FaultSpecRequest(BaseModel):
    step: int = 0
    fault_type: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    tool_name: str | None = None


class SimulationRequest(BaseModel):
    system_prompt: str
    tool_definitions: list[dict[str, Any]]
    initial_user_message: str
    expected_trajectory: list[dict[str, Any]]
    expected_final_output: str = ""
    provider: str = "anthropic"
    model: str = "claude-sonnet-4-20250514"
    fault_specs: list[FaultSpecRequest] = Field(default_factory=list)
    temperature: float = 0.0
    max_steps: int = 25
    seed: int | None = None


@router.post("/run", status_code=status.HTTP_200_OK)
@limiter.limit("20/minute")
async def run_simulation_endpoint(
    request: Request,
    payload: SimulationRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    api_key = _get_api_key(payload.provider)

    context = AgentContext(
        system_prompt=payload.system_prompt,
        tool_definitions=payload.tool_definitions,
        initial_user_message=payload.initial_user_message,
        expected_trajectory=payload.expected_trajectory,
        expected_final_output=payload.expected_final_output,
    )

    config = SimulationConfig(
        provider=payload.provider,
        model=payload.model,
        api_key=api_key,
        max_steps=payload.max_steps,
        temperature=payload.temperature,
    )

    fault_specs = [
        FaultSpec(
            step=f.step,
            fault_type=FaultType(f.fault_type),
            parameters=f.parameters,
            tool_name=f.tool_name,
        )
        for f in payload.fault_specs
    ]

    result = run_simulation(
        context=context,
        config=config,
        fault_specs=fault_specs if fault_specs else None,
        seed=payload.seed,
    )

    assertions = evaluate_simulation(result)
    output = result.to_dict()
    output["assertions"] = [
        {
            "name": a.name,
            "passed": a.passed,
            "description": a.description,
            "expected": a.expected,
            "actual": a.actual,
            "severity": a.severity,
        }
        for a in assertions
    ]
    output["all_passed"] = all(a.passed for a in assertions if a.severity == "error")
    return output


class ScenarioGenerateRequest(BaseModel):
    expected_trajectory: list[dict[str, Any]]
    agent_id: UUID | None = None
    include_cascade: bool = True
    include_edge_cases: bool = True
    include_multi_fault: bool = True


@router.post("/generate-scenarios")
async def generate_scenarios_endpoint(
    payload: ScenarioGenerateRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    if payload.agent_id:
        scenarios = await generate_from_world_model(
            org_id=user.org_id,
            agent_id=payload.agent_id,
            expected_trajectory=payload.expected_trajectory,
            include_cascade=payload.include_cascade,
            include_edge_cases=payload.include_edge_cases,
            include_multi_fault=payload.include_multi_fault,
        )
        source = "world_model"
    else:
        scenarios = generate_static_scenarios(payload.expected_trajectory)
        source = "static"

    return {"scenarios": scenarios, "count": len(scenarios), "source": source}


class BatchSimulationRequest(BaseModel):
    system_prompt: str
    tool_definitions: list[dict[str, Any]]
    initial_user_message: str
    expected_trajectory: list[dict[str, Any]]
    expected_final_output: str = ""
    provider: str = "anthropic"
    model: str = "claude-sonnet-4-20250514"
    scenarios: list[dict[str, Any]] = Field(default_factory=list)
    temperature: float = 0.0
    max_steps: int = 25


@router.post("/run-batch")
@limiter.limit("5/minute")
async def run_batch_simulation(
    request: Request,
    payload: BatchSimulationRequest,
    user: CurrentUser = require_minimum_role("MEMBER"),
) -> dict[str, Any]:
    """Run multiple simulation scenarios in sequence.

    Each scenario defines its own fault_specs. Results are collected
    with pass/fail summary.
    """
    api_key = _get_api_key(payload.provider)

    context = AgentContext(
        system_prompt=payload.system_prompt,
        tool_definitions=payload.tool_definitions,
        initial_user_message=payload.initial_user_message,
        expected_trajectory=payload.expected_trajectory,
        expected_final_output=payload.expected_final_output,
    )

    config = SimulationConfig(
        provider=payload.provider,
        model=payload.model,
        api_key=api_key,
        max_steps=payload.max_steps,
        temperature=payload.temperature,
    )

    results = []
    total_cost = 0.0

    for scenario in payload.scenarios:
        fault_specs = [
            FaultSpec(
                step=f.get("step", 0),
                fault_type=FaultType(f["fault_type"]),
                parameters=f.get("parameters", {}),
                tool_name=f.get("tool_name"),
            )
            for f in scenario.get("fault_specs", [])
        ]

        result = run_simulation(
            context=context,
            config=config,
            fault_specs=fault_specs if fault_specs else None,
        )
        total_cost += result.total_cost_usd

        results.append(
            {
                "scenario": scenario["name"],
                "completed": result.completed,
                "faults_injected": result.faults_injected,
                "faults_handled": result.faults_handled,
                "faults_caused_failure": result.faults_caused_failure,
                "decision_match_rate": result.decision_match_rate,
                "cost_usd": result.total_cost_usd,
                "duration_ms": result.total_duration_ms,
                "steps": len(result.steps),
            }
        )

    passed = sum(1 for r in results if r["completed"] and r["faults_caused_failure"] == 0)
    failed = len(results) - passed

    batch_assertions = evaluate_batch(results)

    return {
        "total_scenarios": len(results),
        "passed": passed,
        "failed": failed,
        "total_cost_usd": round(total_cost, 4),
        "results": results,
        "assertions": [
            {
                "name": a.name,
                "passed": a.passed,
                "description": a.description,
                "expected": a.expected,
                "actual": a.actual,
                "severity": a.severity,
            }
            for a in batch_assertions
        ],
    }


def _get_api_key(provider: str) -> str:
    if provider == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "")
    elif provider == "gemini":
        key = os.environ.get("GEMINI_API_KEY", "")
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported provider: {provider}",
        )
    if not key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{provider.upper()}_API_KEY not configured on server",
        )
    return key
