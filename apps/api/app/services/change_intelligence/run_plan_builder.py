"""RunPlan builder — deterministic test selection from classified ChangeSets.

v1 targeting: agent-scoped suite selection. All non-empty suites for each
affected agent are selected. There is no per-suite or per-case coverage
metadata yet, so we cannot do category->case precision targeting.

Categories are used for:
- priority (which suites are more urgent)
- blast_radius (how many agents affected + uncertainty)
- confidence (how well we can target)
- rationale (human-readable explanation)

Actual selection is:
- all non-empty suites for each affected agent
- case_ids=[] means run the whole suite
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Categories that indicate high priority — direct behavioral impact
_HIGH_PRIORITY_CATEGORIES = frozenset({
    "contract_change",
    "prompt_change",
    "tool_schema_change",
    "tool_permission_change",
    "unknown",
    "runtime_dependency_change",
})

# Categories that indicate medium priority — indirect behavioral impact
_MEDIUM_PRIORITY_CATEGORIES = frozenset({
    "model_provider_change",
    "retrieval_config_change",
    "memory_state_change",
    "budget_economic_change",
})

# Categories that widen blast radius due to cross-cutting uncertainty
_BROAD_CATEGORIES = frozenset({"unknown", "runtime_dependency_change"})


@dataclass
class SuiteInventoryItem:
    """A test suite available for an agent, with its case count."""

    suite_id: str
    agent_id: str
    suite_name: str
    case_count: int


@dataclass
class PlannedRunItem:
    """A single planned test run within a RunPlan."""

    suite_id: str
    agent_id: str
    case_ids: list[str]  # empty = run whole suite
    selection_reason: str
    triggered_by_categories: list[str]
    priority: str  # "high", "medium", "low"


@dataclass
class RunPlanDraft:
    """The output of the planning function — ready to persist."""

    items: list[PlannedRunItem] = field(default_factory=list)
    total_suites: int = 0
    total_cases: int = 0
    blast_radius: str = "unknown"
    confidence: float = 0.0
    rationale: str = ""
    affected_agent_ids: list[str] = field(default_factory=list)
    mode: str = "warn"


def build_run_plan(
    affected_agent_ids: list[str],
    suite_inventory: list[SuiteInventoryItem],
    classification_summary: dict[str, Any],
) -> RunPlanDraft:
    """Build a RunPlan from classified change intelligence.

    Args:
        affected_agent_ids: Agent IDs affected by the change (from agent_mapper).
        suite_inventory: Available test suites per agent with case counts.
        classification_summary: Output of summarize_classifications().

    Returns:
        RunPlanDraft ready for persistence.
    """
    top_categories = classification_summary.get("top_categories", [])
    has_unknown = classification_summary.get("has_unknown", False)
    category_set = set(top_categories)

    # --- Priority ---
    priority = _compute_priority(category_set)

    # --- Blast radius ---
    blast_radius = _compute_blast_radius(affected_agent_ids, category_set)

    # --- Select suites ---
    # v1: all non-empty suites for each affected agent
    agent_id_set = set(affected_agent_ids)
    items: list[PlannedRunItem] = []
    total_cases = 0

    for inv in suite_inventory:
        if inv.agent_id not in agent_id_set:
            continue
        if inv.case_count <= 0:
            continue

        # Determine which top categories caused this agent to be included.
        # In v1 we cannot attribute categories to specific suites, so we
        # report all top categories as the trigger for every suite.
        items.append(PlannedRunItem(
            suite_id=inv.suite_id,
            agent_id=inv.agent_id,
            case_ids=[],  # v1: run whole suite
            selection_reason=(
                f"v1 agent-scoped targeting: running all {inv.case_count} cases "
                f"in suite '{inv.suite_name}' for affected agent {inv.agent_id}. "
                f"Per-suite/per-case coverage metadata is not yet available, so all "
                f"non-empty suites for affected agents are included."
            ),
            triggered_by_categories=top_categories,
            priority=priority,
        ))
        total_cases += inv.case_count

    total_suites = len(items)

    # --- Confidence ---
    confidence = _compute_confidence(
        affected_agent_ids=affected_agent_ids,
        suite_inventory=suite_inventory,
        has_unknown=has_unknown,
        category_set=category_set,
    )

    # --- Rationale ---
    rationale = _build_rationale(
        affected_agent_ids=affected_agent_ids,
        top_categories=top_categories,
        total_suites=total_suites,
        total_cases=total_cases,
        has_unknown=has_unknown,
        category_set=category_set,
        suite_inventory=suite_inventory,
    )

    return RunPlanDraft(
        items=items,
        total_suites=total_suites,
        total_cases=total_cases,
        blast_radius=blast_radius,
        confidence=confidence,
        rationale=rationale,
        affected_agent_ids=affected_agent_ids,
        mode="warn",
    )


def _compute_priority(category_set: set[str]) -> str:
    """Determine the highest priority from the present categories.

    - high: any high-priority category is present
    - medium: any medium-priority category is present
    - low: only if none of the above apply (very rare residual case,
      e.g. a future category not in either set)
    """
    if category_set & _HIGH_PRIORITY_CATEGORIES:
        return "high"
    if category_set & _MEDIUM_PRIORITY_CATEGORIES:
        return "medium"
    return "low"


def _compute_blast_radius(
    affected_agent_ids: list[str],
    category_set: set[str],
) -> str:
    """Determine blast radius from agent count and uncertainty categories.

    - unknown: no affected agents identified
    - broad: >3 agents OR cross-cutting uncertainty categories present
    - medium: 2-3 affected agents
    - narrow: exactly 1 agent with no cross-cutting categories
    """
    n = len(affected_agent_ids)
    has_broad = bool(category_set & _BROAD_CATEGORIES)

    if n == 0:
        return "unknown"
    if n > 3 or has_broad:
        return "broad"
    if n >= 2:
        return "medium"
    return "narrow"


def _compute_confidence(
    affected_agent_ids: list[str],
    suite_inventory: list[SuiteInventoryItem],
    has_unknown: bool,
    category_set: set[str],
) -> float:
    """Compute targeting confidence score.

    Base confidence: 0.8 (we know affected agents and have suites).
    Penalties:
    - 'unknown' category present: -0.2
    - 'runtime_dependency_change' present: -0.1
    - some affected agents have no suites: -0.15
    - no affected agents matched: set to 0.2
    Result is clamped to [0.1, 0.95].
    """
    if not affected_agent_ids:
        return 0.2

    conf = 0.8

    if has_unknown:
        conf -= 0.2
    if "runtime_dependency_change" in category_set:
        conf -= 0.1

    # Check if all affected agents have at least one non-empty suite
    agents_with_suites = {
        inv.agent_id for inv in suite_inventory if inv.case_count > 0
    }
    agents_without_suites = set(affected_agent_ids) - agents_with_suites
    if agents_without_suites:
        conf -= 0.15

    return max(0.1, min(0.95, round(conf, 2)))


def _build_rationale(
    affected_agent_ids: list[str],
    top_categories: list[str],
    total_suites: int,
    total_cases: int,
    has_unknown: bool,
    category_set: set[str],
    suite_inventory: list[SuiteInventoryItem],
) -> str:
    """Build a human-readable rationale for the run plan."""
    parts: list[str] = []

    # Agent count
    n_agents = len(affected_agent_ids)
    if n_agents == 0:
        parts.append("No affected agents identified from the change classification.")
    else:
        parts.append(f"{n_agents} affected agent(s) identified.")

    # Top categories
    if top_categories:
        parts.append(f"Top change categories: {', '.join(top_categories[:5])}.")

    # Suite selection
    if total_suites > 0:
        parts.append(
            f"Selected {total_suites} suite(s) with {total_cases} total case(s) "
            f"using v1 agent-scoped targeting (all non-empty suites per affected agent)."
        )
    elif n_agents > 0:
        agents_with_suites = {
            inv.agent_id for inv in suite_inventory if inv.case_count > 0
        }
        agents_without = set(affected_agent_ids) - agents_with_suites
        parts.append(
            f"No test suites selected: {len(agents_without)} affected agent(s) "
            f"have no test suites with cases."
        )
    else:
        parts.append("No test suites selected because no agents were affected.")

    # Uncertainty
    uncertainties: list[str] = []
    if has_unknown:
        uncertainties.append("some files could not be classified (unknown category)")
    if "runtime_dependency_change" in category_set:
        uncertainties.append("runtime dependency changes may affect any agent")
    if uncertainties:
        parts.append(f"Uncertainty: {'; '.join(uncertainties)}.")

    return " ".join(parts)
