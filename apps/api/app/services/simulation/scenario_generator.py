"""Auto-generate test scenarios from production data.

Two modes:
1. Production-driven: queries ClickHouse for actual failure patterns (deterministic,
   no LLM calls). Generates scenarios specific to THIS agent's observed failures.
2. Static fallback: minimal generic scenarios when no production data exists.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.services.fault_taxonomy import get_fault_taxonomy


async def generate_from_world_model(
    org_id: UUID,
    agent_id: UUID,
    expected_trajectory: list[dict[str, Any]],
    include_cascade: bool = True,
    include_edge_cases: bool = True,
    include_multi_fault: bool = True,
) -> list[dict[str, Any]]:
    """Generate scenarios using actual production failure data.

    Uses ClickHouse aggregations (fast, deterministic, no LLM).
    """
    classified = get_fault_taxonomy(org_id, agent_id)

    scenarios: list[dict[str, Any]] = []

    scenarios.append(
        {
            "name": "baseline_no_faults",
            "description": "Baseline: no faults, verify agent makes same decisions",
            "fault_specs": [],
            "source": "baseline",
        }
    )

    if include_cascade:
        scenarios.extend(_build_cascade(expected_trajectory, classified))

    if include_edge_cases:
        scenarios.extend(_build_edge_cases(expected_trajectory, classified))

    if include_multi_fault and len(expected_trajectory) >= 2:
        scenarios.extend(_build_multi_fault(expected_trajectory, classified))

    return scenarios


def generate_static_scenarios(
    expected_trajectory: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fallback: minimal generic scenarios when no production data exists."""
    scenarios = [
        {
            "name": "baseline_no_faults",
            "description": "Baseline: no faults",
            "fault_specs": [],
            "source": "static",
        }
    ]

    for step_idx, entry in enumerate(expected_trajectory):
        tool_name = entry.get("tool_name", f"step_{step_idx}")
        scenarios.append(
            {
                "name": f"static_{tool_name}_timeout_step{step_idx}",
                "description": f"{tool_name} times out at step {step_idx}",
                "fault_specs": [
                    {"step": step_idx, "fault_type": "timeout", "parameters": {}},
                ],
                "source": "static",
            }
        )
        scenarios.append(
            {
                "name": f"static_{tool_name}_server_error_step{step_idx}",
                "description": f"{tool_name} returns 500 at step {step_idx}",
                "fault_specs": [
                    {"step": step_idx, "fault_type": "server_error", "parameters": {}},
                ],
                "source": "static",
            }
        )

    return scenarios


def _build_cascade(
    trajectory: list[dict[str, Any]],
    classified: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """One fault per step, using the tool's actual observed failure mode."""
    scenarios = []
    for step_idx, entry in enumerate(trajectory):
        tool_name = entry.get("tool_name", "")
        faults = classified.get(tool_name, [])

        if faults:
            for fault in faults:
                ft = fault["fault_type"]
                params = fault.get("parameters", {})
                freq = fault.get("frequency", 0)
                scenarios.append(
                    {
                        "name": f"prod_{tool_name}_{ft}_step{step_idx}",
                        "description": (
                            f"{tool_name} experiences {ft} at step {step_idx} "
                            f"(observed {freq}x in production)"
                        ),
                        "fault_specs": [
                            {
                                "step": step_idx,
                                "fault_type": ft,
                                "parameters": params,
                                "tool_name": tool_name,
                            }
                        ],
                        "source": "production",
                    }
                )
        else:
            # No production errors for this tool — test timeout as baseline
            scenarios.append(
                {
                    "name": f"default_{tool_name}_timeout_step{step_idx}",
                    "description": f"{tool_name} default timeout test",
                    "fault_specs": [
                        {
                            "step": step_idx,
                            "fault_type": "timeout",
                            "parameters": {},
                        }
                    ],
                    "source": "default",
                }
            )

    return scenarios


def _build_edge_cases(
    trajectory: list[dict[str, Any]],
    classified: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """All classified fault types per tool."""
    scenarios = []
    for step_idx, entry in enumerate(trajectory):
        tool_name = entry.get("tool_name", "")
        for fault in classified.get(tool_name, []):
            ft = fault["fault_type"]
            params = fault.get("parameters", {})
            scenarios.append(
                {
                    "name": f"edge_{tool_name}_{ft}_step{step_idx}",
                    "description": f"{tool_name} edge case: {ft}",
                    "fault_specs": [
                        {
                            "step": step_idx,
                            "fault_type": ft,
                            "parameters": params,
                            "tool_name": tool_name,
                        }
                    ],
                    "source": "production",
                }
            )
    return scenarios


def _build_multi_fault(
    trajectory: list[dict[str, Any]],
    classified: dict[str, list[dict[str, Any]]],
    max_scenarios: int = 15,
) -> list[dict[str, Any]]:
    """Pairs of tools failing simultaneously."""
    scenarios = []
    n = len(trajectory)
    count = 0

    for i in range(n):
        for j in range(i + 1, n):
            if count >= max_scenarios:
                return scenarios

            tool_i = trajectory[i].get("tool_name", "")
            tool_j = trajectory[j].get("tool_name", "")
            faults_i = classified.get(tool_i, [{"fault_type": "timeout", "parameters": {}}])
            faults_j = classified.get(tool_j, [{"fault_type": "timeout", "parameters": {}}])

            if faults_i and faults_j:
                fi = faults_i[0]
                fj = faults_j[0]
                scenarios.append(
                    {
                        "name": (f"multi_{tool_i}_{fi['fault_type']}+{tool_j}_{fj['fault_type']}"),
                        "description": (
                            f"{tool_i} ({fi['fault_type']}) and "
                            f"{tool_j} ({fj['fault_type']}) fail simultaneously"
                        ),
                        "fault_specs": [
                            {
                                "step": i,
                                "fault_type": fi["fault_type"],
                                "parameters": fi.get("parameters", {}),
                                "tool_name": tool_i,
                            },
                            {
                                "step": j,
                                "fault_type": fj["fault_type"],
                                "parameters": fj.get("parameters", {}),
                                "tool_name": tool_j,
                            },
                        ],
                        "source": "production",
                    }
                )
                count += 1

    return scenarios
