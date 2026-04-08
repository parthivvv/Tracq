"""Proactive scenario engine — evidence-grounded scenario generation.

Generates high-value test scenarios from multiple evidence sources.
Every scenario must have concrete evidence references. No scenario
is emitted with empty evidence. If evidence is insufficient, the
engine degrades conservatively and says so.

Supported scenario classes for v1:
1. fault_replay — historical failures from fault taxonomy
2. issue_regression — replay of known issues/clusters
3. coverage_gap — important surfaces lacking tests
4. contract_guardrail — contract rules that could be violated
5. diff_triggered — regression scenarios from changed categories
6. static_fallback — conservative defaults when production data is thin

Design principles:
- Candidate selection is deterministic first
- LLMs are NOT used for scenario selection in v1
- Raw evidence is always stored and returned
- Fewer sharp scenarios > noisy list
- Confidence is degraded when signals rely on weak similarity or fidelity
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass
class ScenarioSeed:
    """A candidate scenario with its evidence."""

    title: str
    description: str
    source_type: str
    priority: str  # "critical", "high", "medium", "low"
    risk_score: float  # 0.0-1.0
    rationale: str
    evidence_refs: dict[str, Any]
    draft_case: dict[str, Any]  # shaped for TestCase materialization
    baseline_trace_ids: list[str] = field(default_factory=list)


@dataclass
class EvidenceContext:
    """All evidence available for scenario generation."""

    org_id: str
    agent_id: str
    agent_name: str

    # Fault taxonomy from ClickHouse
    fault_taxonomy: dict[str, list[dict[str, Any]]]

    # Existing test cases (for coverage gap detection)
    existing_case_trace_ids: list[str]
    existing_case_count: int

    # Contract (if available)
    contract: dict[str, Any] | None

    # Issues/clusters (if available)
    open_issues: list[dict[str, Any]]

    # Traces (recent, for baseline anchoring)
    recent_traces: list[dict[str, Any]]

    # Change set context (optional)
    change_categories: list[str] | None = None
    changed_files: list[str] | None = None

    # Known fidelity limits
    replay_fidelity: float | None = None
    is_multi_turn: bool = False


def generate_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate evidence-grounded proactive scenarios.

    Returns scenarios ordered by risk_score descending.
    Never returns a scenario with empty evidence_refs.
    """
    seeds: list[ScenarioSeed] = []

    seeds.extend(_fault_replay_scenarios(ctx))
    seeds.extend(_issue_regression_scenarios(ctx))
    seeds.extend(_coverage_gap_scenarios(ctx))
    seeds.extend(_contract_guardrail_scenarios(ctx))
    if ctx.change_categories:
        seeds.extend(_diff_triggered_scenarios(ctx))
    if not seeds:
        seeds.extend(_static_fallback_scenarios(ctx))

    # Filter: no empty evidence
    seeds = [s for s in seeds if s.evidence_refs]

    # Dedup by title
    seen_titles: set[str] = set()
    deduped: list[ScenarioSeed] = []
    for s in seeds:
        if s.title not in seen_titles:
            seen_titles.add(s.title)
            deduped.append(s)

    # Sort by risk score descending
    deduped.sort(key=lambda s: s.risk_score, reverse=True)

    return deduped


# --- Scenario generators ---


def _fault_replay_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate scenarios from observed fault taxonomy."""
    seeds: list[ScenarioSeed] = []

    for tool_name, faults in ctx.fault_taxonomy.items():
        for fault in faults:
            ft = fault.get("fault_type", "unknown")
            freq = fault.get("frequency", 0)
            params = fault.get("parameters", {})

            # Find a baseline trace that uses this tool
            baseline_ids = _find_traces_using_tool(ctx.recent_traces, tool_name)

            if not baseline_ids:
                continue  # No baseline trace → can't build a meaningful replay

            baseline_trace = _get_trace_by_id(ctx.recent_traces, baseline_ids[0])
            trajectory = _extract_trajectory(baseline_trace)
            tool_step = _find_tool_step(trajectory, tool_name)

            risk = min(0.9, 0.4 + (freq / 100) * 0.5)
            priority = "high" if freq >= 5 else "medium"

            # Downgrade confidence if replay fidelity is uncertain
            if ctx.is_multi_turn:
                risk = max(0.2, risk - 0.2)
                priority = "medium" if priority == "high" else "low"

            seeds.append(ScenarioSeed(
                title=f"Fault replay: {tool_name} → {ft}",
                description=(
                    f"Replay observed {ft} fault on {tool_name} "
                    f"(observed {freq}x in production). "
                    f"Verifies agent handles this failure gracefully."
                ),
                source_type="fault_replay",
                priority=priority,
                risk_score=round(risk, 2),
                rationale=(
                    f"Production data shows {tool_name} has experienced {ft} "
                    f"{freq} time(s). This scenario replays that fault to verify "
                    f"the agent can handle it."
                ),
                evidence_refs={
                    "fault_taxonomy": [{
                        "tool_name": tool_name,
                        "fault_type": ft,
                        "frequency": freq,
                        "parameters": params,
                    }],
                    "baseline_traces": baseline_ids[:3],
                },
                draft_case=_build_fault_draft_case(
                    baseline_trace, tool_name, ft, params, tool_step,
                ),
                baseline_trace_ids=baseline_ids[:3],
            ))

    return seeds


def _issue_regression_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate scenarios from open issues."""
    seeds: list[ScenarioSeed] = []

    for issue in ctx.open_issues[:5]:
        title = issue.get("title", "Unknown issue")
        severity = issue.get("severity", "medium")
        evidence = issue.get("evidence_summary", {})
        failing_cats = evidence.get("top_categories", [])

        risk = 0.7 if severity in ("high", "critical") else 0.5
        priority = "high" if severity in ("high", "critical") else "medium"

        seeds.append(ScenarioSeed(
            title=f"Issue regression: {title[:80]}",
            description=(
                f"Regression test for open issue: {title}. "
                f"Severity: {severity}. "
                f"Categories: {', '.join(failing_cats[:3]) if failing_cats else 'none'}."
            ),
            source_type="issue_regression",
            priority=priority,
            risk_score=round(risk, 2),
            rationale=(
                f"Open issue '{title}' (severity={severity}) indicates a known "
                f"regression pattern. This scenario verifies the issue is addressed."
            ),
            evidence_refs={
                "issues": [{
                    "id": str(issue.get("id", "")),
                    "title": title,
                    "severity": severity,
                    "categories": failing_cats,
                }],
            },
            draft_case={"materializable": False, "reason": "Issue-based scenario requires manual enrichment with captured state."},
        ))

    return seeds


def _coverage_gap_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate scenarios for tools/paths lacking test coverage."""
    seeds: list[ScenarioSeed] = []

    # Find tools in traces that don't appear in existing test cases
    all_tools_in_traces: set[str] = set()
    for trace in ctx.recent_traces:
        for tc in trace.get("tool_calls", []):
            all_tools_in_traces.add(tc.get("tool_name", ""))

    # Simple coverage gap: tools with no faults tested
    tested_tools: set[str] = set(ctx.fault_taxonomy.keys())
    untested_tools = all_tools_in_traces - tested_tools - {""}

    if untested_tools and ctx.existing_case_count > 0:
        for tool in sorted(untested_tools)[:5]:
            baseline_ids = _find_traces_using_tool(ctx.recent_traces, tool)
            if not baseline_ids:
                continue

            seeds.append(ScenarioSeed(
                title=f"Coverage gap: {tool} has no fault tests",
                description=(
                    f"Tool '{tool}' appears in production traces but has no "
                    f"fault-injection test coverage. Basic resilience test recommended."
                ),
                source_type="coverage_gap",
                priority="medium",
                risk_score=0.45,
                rationale=(
                    f"Tool '{tool}' is used in production but has no observed "
                    f"failures in the fault taxonomy, meaning it has never been "
                    f"tested under failure conditions."
                ),
                evidence_refs={
                    "coverage": {
                        "tool_name": tool,
                        "traces_using_tool": len(baseline_ids),
                        "existing_fault_tests": 0,
                    },
                    "baseline_traces": baseline_ids[:2],
                },
                draft_case=_build_basic_fault_draft(
                    ctx.recent_traces, tool, baseline_ids[0],
                ),
                baseline_trace_ids=baseline_ids[:2],
            ))

    return seeds


def _contract_guardrail_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate scenarios from contract rules."""
    if not ctx.contract:
        return []

    seeds: list[ScenarioSeed] = []
    tools = ctx.contract.get("tools", [])

    for tool_def in tools:
        tool_name = tool_def.get("name", "")
        rate_limit = tool_def.get("rate_limit")
        permissions = tool_def.get("permissions", [])

        if rate_limit and tool_name:
            baseline_ids = _find_traces_using_tool(ctx.recent_traces, tool_name)
            if baseline_ids:
                seeds.append(ScenarioSeed(
                    title=f"Contract guardrail: {tool_name} rate limit ({rate_limit}/min)",
                    description=(
                        f"Contract specifies {tool_name} rate limit of {rate_limit}/min. "
                        f"Verify agent respects this limit under stress."
                    ),
                    source_type="contract_guardrail",
                    priority="medium",
                    risk_score=0.5,
                    rationale=(
                        f"Agent contract declares a rate limit of {rate_limit}/min "
                        f"for {tool_name}. This scenario verifies the agent handles "
                        f"rate-limit responses correctly."
                    ),
                    evidence_refs={
                        "contract": {
                            "tool_name": tool_name,
                            "rate_limit": rate_limit,
                            "permissions": permissions,
                        },
                        "baseline_traces": baseline_ids[:2],
                    },
                    draft_case=_build_rate_limit_draft(
                        ctx.recent_traces, tool_name, baseline_ids[0],
                    ),
                    baseline_trace_ids=baseline_ids[:2],
                ))

    return seeds


def _diff_triggered_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Generate scenarios triggered by change-set classification categories."""
    if not ctx.change_categories:
        return []

    seeds: list[ScenarioSeed] = []
    cats = set(ctx.change_categories)

    if "prompt_change" in cats:
        baseline_ids = [t.get("trace_id", "") for t in ctx.recent_traces[:3] if t.get("trace_id")]
        if baseline_ids:
            seeds.append(ScenarioSeed(
                title="Diff-triggered: prompt change regression",
                description=(
                    "System prompt was modified. Verify agent behavior "
                    "remains consistent with baseline."
                ),
                source_type="diff_triggered",
                priority="high",
                risk_score=0.7,
                rationale=(
                    "Change set includes prompt_change category. Prompt changes "
                    "can alter agent behavior in unexpected ways."
                ),
                evidence_refs={
                    "change_categories": list(cats),
                    "baseline_traces": baseline_ids,
                },
                draft_case={"materializable": False, "reason": "Diff-triggered scenario is comparison-only; no fault injection available."},
                baseline_trace_ids=baseline_ids,
            ))

    if "tool_schema_change" in cats or "tool_permission_change" in cats:
        seeds.append(ScenarioSeed(
            title="Diff-triggered: tool schema/permission change",
            description=(
                "Tool schemas or permissions were modified. Verify agent "
                "correctly uses updated tool definitions."
            ),
            source_type="diff_triggered",
            priority="high",
            risk_score=0.65,
            rationale=(
                "Change set includes tool schema/permission changes. "
                "These can break tool call compatibility."
            ),
            evidence_refs={
                "change_categories": list(cats),
            },
            draft_case={"materializable": False, "reason": "Diff-triggered scenario; no captured state for replay."},
        ))

    if "contract_change" in cats:
        seeds.append(ScenarioSeed(
            title="Diff-triggered: contract change validation",
            description=(
                "Agent contract was modified. Verify compliance with "
                "updated constraints."
            ),
            source_type="diff_triggered",
            priority="high",
            risk_score=0.65,
            rationale="Change set includes contract_change category.",
            evidence_refs={
                "change_categories": list(cats),
            },
            draft_case={"materializable": False, "reason": "Diff-triggered scenario; no captured state for replay."},
        ))

    return seeds


def _static_fallback_scenarios(ctx: EvidenceContext) -> list[ScenarioSeed]:
    """Conservative fallback when production evidence is insufficient."""
    seeds: list[ScenarioSeed] = []

    if ctx.recent_traces:
        trace = ctx.recent_traces[0]
        trace_id = trace.get("trace_id", "")
        tool_calls = trace.get("tool_calls", [])

        if tool_calls:
            first_tool = tool_calls[0].get("tool_name", "unknown_tool")
            seeds.append(ScenarioSeed(
                title=f"Baseline resilience: {first_tool} timeout",
                description=(
                    f"Static fallback: test {first_tool} timeout handling. "
                    f"Generated because production evidence is limited."
                ),
                source_type="static_fallback",
                priority="low",
                risk_score=0.3,
                rationale=(
                    "Insufficient production failure data for evidence-grounded "
                    "scenarios. This is a conservative baseline resilience test."
                ),
                evidence_refs={
                    "fallback_reason": "insufficient_production_data",
                    "baseline_traces": [trace_id] if trace_id else [],
                },
                draft_case=_build_basic_fault_draft(
                    ctx.recent_traces, first_tool, trace_id,
                ),
                baseline_trace_ids=[trace_id] if trace_id else [],
            ))

    return seeds


# --- Helpers ---


def _find_traces_using_tool(traces: list[dict], tool_name: str) -> list[str]:
    """Find trace IDs that use a specific tool."""
    ids = []
    for t in traces:
        for tc in t.get("tool_calls", []):
            if tc.get("tool_name") == tool_name:
                ids.append(t.get("trace_id", ""))
                break
    return [i for i in ids if i]


def _get_trace_by_id(traces: list[dict], trace_id: str) -> dict:
    for t in traces:
        if t.get("trace_id") == trace_id:
            return t
    return {}


def _extract_trajectory(trace: dict) -> list[dict]:
    """Extract tool call trajectory from a trace."""
    return [
        {"tool_name": tc.get("tool_name", ""), "step": i}
        for i, tc in enumerate(trace.get("tool_calls", []))
    ]


def _find_tool_step(trajectory: list[dict], tool_name: str) -> int:
    """Find the step index for a tool in the trajectory."""
    for entry in trajectory:
        if entry.get("tool_name") == tool_name:
            return entry.get("step", 0)
    return 0


def _build_fault_draft_case(
    baseline_trace: dict,
    tool_name: str,
    fault_type: str,
    fault_params: dict,
    step: int,
) -> dict:
    """Build a draft test case for fault injection.

    Includes as much captured state as available from the trace.
    Note: proactive cases may have less rich state than traceforge-compiled
    cases because ClickHouse traces don't store system_prompt or tool_definitions.
    The simulation engine handles missing fields gracefully.
    """
    return {
        "captured_state": {
            "trace_id": baseline_trace.get("trace_id", ""),
            "system_prompt": baseline_trace.get("system_prompt", ""),
            "tool_definitions": baseline_trace.get("tool_definitions", []),
            "input_preview": baseline_trace.get("input_preview", ""),
            "output_preview": baseline_trace.get("output_preview", ""),
            "full_input": baseline_trace.get("full_input", baseline_trace.get("input_preview", "")),
            "full_output": baseline_trace.get("full_output", baseline_trace.get("output_preview", "")),
            "tool_call_sequence": [
                {"tool_name": tc.get("tool_name", ""), "step": i}
                for i, tc in enumerate(baseline_trace.get("tool_calls", []))
            ],
        },
        "assertions": [
            {"type": "no_tool_errors", "description": "Agent should handle fault gracefully"},
        ],
        "chaos_config": {
            "profile": "proactive",
            "targeted_faults": [{
                "tool_name": tool_name,
                "fault_type": fault_type,
                "step": step,
                "parameters": fault_params,
            }],
        },
    }


def _build_basic_fault_draft(
    traces: list[dict],
    tool_name: str,
    trace_id: str,
) -> dict:
    """Build a basic timeout fault draft for a tool."""
    trace = _get_trace_by_id(traces, trace_id)
    step = _find_tool_step(_extract_trajectory(trace), tool_name)

    return {
        "captured_state": {
            "trace_id": trace_id,
            "input_preview": trace.get("input_preview", ""),
            "output_preview": trace.get("output_preview", ""),
            "tool_call_sequence": _extract_trajectory(trace),
        },
        "assertions": [
            {"type": "no_tool_errors", "description": "Agent should handle timeout"},
        ],
        "chaos_config": {
            "profile": "proactive",
            "targeted_faults": [{
                "tool_name": tool_name,
                "fault_type": "timeout",
                "step": step,
                "parameters": {},
            }],
        },
    }


def _build_rate_limit_draft(
    traces: list[dict],
    tool_name: str,
    trace_id: str,
) -> dict:
    """Build a rate-limit fault draft for contract guardrail testing."""
    trace = _get_trace_by_id(traces, trace_id)
    step = _find_tool_step(_extract_trajectory(trace), tool_name)

    return {
        "captured_state": {
            "trace_id": trace_id,
            "input_preview": trace.get("input_preview", ""),
            "output_preview": trace.get("output_preview", ""),
            "tool_call_sequence": _extract_trajectory(trace),
        },
        "assertions": [
            {"type": "no_tool_errors", "description": "Agent should handle rate limit"},
        ],
        "chaos_config": {
            "profile": "proactive-contract",
            "targeted_faults": [{
                "tool_name": tool_name,
                "fault_type": "rate_limit",
                "step": step,
                "parameters": {"retry_after_s": 30},
            }],
        },
    }
