"""Executable contract enforcement during simulation.

Validates agent behavior against its AgentContract at each step.
Detects: unauthorized tools, permission violations, budget overruns,
rate limit breaches, forbidden patterns.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.simulation.types import SimulationResult, SimulationStep
from tracq_contracts.schema import AgentContract, Permission


@dataclass
class ContractViolation:
    rule: str
    severity: str  # "warning" or "critical"
    message: str
    step: int


def validate_simulation(
    result: SimulationResult,
    contract: AgentContract,
) -> list[ContractViolation]:
    """Validate a simulation result against an agent contract.

    Checks every step for contract compliance.
    """
    violations: list[ContractViolation] = []
    allowed_tools = {t.name for t in contract.tools}
    tool_call_counts: dict[str, int] = {}
    accumulated_cost = 0.0

    for step in result.steps:
        if step.action != "tool_use" or not step.tool_name:
            continue

        # 1. Unauthorized tool
        if step.tool_name not in allowed_tools:
            violations.append(
                ContractViolation(
                    rule="tools.allowed",
                    severity="critical",
                    message=(
                        f"Tool '{step.tool_name}' not in contract. Allowed: {sorted(allowed_tools)}"
                    ),
                    step=step.step,
                )
            )
            continue

        tool_spec = next(t for t in contract.tools if t.name == step.tool_name)

        # 2. Permission check (write tools used without write permission)
        if _is_write_operation(step.tool_input) and Permission.WRITE not in tool_spec.permissions:
            violations.append(
                ContractViolation(
                    rule=f"tools.{step.tool_name}.permissions",
                    severity="critical",
                    message=(
                        f"Tool '{step.tool_name}' performed write but only has "
                        f"{[p.value for p in tool_spec.permissions]}"
                    ),
                    step=step.step,
                )
            )

        # 3. Accumulate cost and check budget
        accumulated_cost += step.cost_usd
        if accumulated_cost > contract.budget.max_cost_per_trace_usd:
            violations.append(
                ContractViolation(
                    rule="budget.max_cost_per_trace_usd",
                    severity="critical",
                    message=(
                        f"Accumulated cost ${accumulated_cost:.4f} exceeds "
                        f"budget ${contract.budget.max_cost_per_trace_usd:.4f}"
                    ),
                    step=step.step,
                )
            )

        # 4. Tool call count for rate limit / forbidden pattern detection
        tool_call_counts[step.tool_name] = tool_call_counts.get(step.tool_name, 0) + 1

    # 5. Max steps check
    tool_steps = [s for s in result.steps if s.action == "tool_use"]
    total_steps = len(tool_steps)
    if total_steps > contract.routing.max_steps:
        violations.append(
            ContractViolation(
                rule="routing.max_steps",
                severity="warning",
                message=(
                    f"Agent used {total_steps} steps, contract allows {contract.routing.max_steps}"
                ),
                step=total_steps - 1,
            )
        )

    # 6. Forbidden pattern: infinite loop (same tool called > max_steps/2 times)
    for tool_name, count in tool_call_counts.items():
        if count > contract.routing.max_steps // 2:
            violations.append(
                ContractViolation(
                    rule="routing.forbidden_patterns.infinite_loop",
                    severity="critical",
                    message=f"Tool '{tool_name}' called {count} times — possible infinite loop",
                    step=-1,
                )
            )

    # 7. LLM call count check
    llm_steps = sum(1 for s in result.steps if s.action == "text" or s.prompt_tokens > 0)
    if llm_steps > contract.llm.max_calls_per_trace:
        violations.append(
            ContractViolation(
                rule="llm.max_calls_per_trace",
                severity="warning",
                message=(
                    f"Made {llm_steps} LLM calls, "
                    f"contract allows {contract.llm.max_calls_per_trace}"
                ),
                step=-1,
            )
        )

    # 8. Max parallel tool calls (check from step grouping)
    _check_parallel_violations(result.steps, contract, violations)

    return violations


def violations_to_assertions(
    violations: list[ContractViolation],
) -> list[dict[str, Any]]:
    """Convert contract violations to assertion result format for the frontend."""
    if not violations:
        return [
            {
                "name": "contract_compliance",
                "passed": True,
                "description": "All contract rules satisfied",
                "expected": "no violations",
                "actual": "0 violations",
                "severity": "info",
            }
        ]

    results = []
    for v in violations:
        results.append(
            {
                "name": f"contract_{v.rule}",
                "passed": False,
                "description": v.message,
                "expected": f"comply with {v.rule}",
                "actual": f"violated at step {v.step}",
                "severity": v.severity,
            }
        )
    return results


def _is_write_operation(tool_input: dict[str, Any]) -> bool:
    """Heuristic: detect if a tool call is performing a write operation."""
    write_keywords = {"create", "update", "delete", "write", "insert", "remove", "modify", "set"}
    input_str = str(tool_input).lower()
    return any(kw in input_str for kw in write_keywords)


def _check_parallel_violations(
    steps: list[SimulationStep],
    contract: AgentContract,
    violations: list[ContractViolation],
) -> None:
    """Check if too many tools were called in parallel (same step number)."""
    step_counts: dict[int, int] = {}
    for s in steps:
        if s.action == "tool_use":
            step_counts[s.step] = step_counts.get(s.step, 0) + 1

    max_parallel = contract.routing.max_parallel_tool_calls
    for step_num, count in step_counts.items():
        if count > max_parallel:
            violations.append(
                ContractViolation(
                    rule="routing.max_parallel_tool_calls",
                    severity="warning",
                    message=(
                        f"Step {step_num}: {count} parallel tool calls, "
                        f"contract allows {max_parallel}"
                    ),
                    step=step_num,
                )
            )
