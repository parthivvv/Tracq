"""Tests for the RunPlan builder — deterministic test selection logic.

Tests the pure planning function directly with controlled inputs.
No database required.
"""

from __future__ import annotations

from app.services.change_intelligence.run_plan_builder import (
    RunPlanDraft,
    SuiteInventoryItem,
    build_run_plan,
)


def _make_inventory(agent_id: str, suites: list[tuple[str, str, int]]) -> list[SuiteInventoryItem]:
    """Helper: create inventory items for an agent."""
    return [
        SuiteInventoryItem(
            suite_id=sid, agent_id=agent_id, suite_name=name, case_count=count,
        )
        for sid, name, count in suites
    ]


def _make_summary(top_categories: list[str], has_unknown: bool = False) -> dict:
    return {
        "total_files": 5,
        "top_categories": top_categories,
        "has_unknown": has_unknown,
        "category_counts": {c: 1 for c in top_categories},
        "avg_confidence": 0.8,
    }


class TestSuiteSelection:
    def test_all_nonempty_suites_selected_for_affected_agent(self):
        """v1 selects all non-empty suites for each affected agent."""
        inventory = _make_inventory("agent-1", [
            ("suite-a", "regression", 10),
            ("suite-b", "smoke", 3),
        ])
        draft = build_run_plan(
            affected_agent_ids=["agent-1"],
            suite_inventory=inventory,
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.total_suites == 2
        assert draft.total_cases == 13
        assert len(draft.items) == 2
        suite_ids = {item.suite_id for item in draft.items}
        assert suite_ids == {"suite-a", "suite-b"}

    def test_suite_with_zero_cases_excluded(self):
        """Suites with zero cases are excluded from the plan."""
        inventory = _make_inventory("agent-1", [
            ("suite-a", "regression", 5),
            ("suite-empty", "empty", 0),
        ])
        draft = build_run_plan(
            affected_agent_ids=["agent-1"],
            suite_inventory=inventory,
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.total_suites == 1
        assert draft.total_cases == 5
        assert draft.items[0].suite_id == "suite-a"

    def test_unaffected_agents_suites_excluded(self):
        """Suites for agents not in affected_agent_ids are excluded."""
        inventory = [
            *_make_inventory("agent-1", [("suite-a", "regression", 5)]),
            *_make_inventory("agent-2", [("suite-b", "smoke", 3)]),
        ]
        draft = build_run_plan(
            affected_agent_ids=["agent-1"],
            suite_inventory=inventory,
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.total_suites == 1
        assert draft.items[0].agent_id == "agent-1"

    def test_case_ids_always_empty_in_v1(self):
        """v1 always runs whole suites — case_ids is always empty."""
        inventory = _make_inventory("agent-1", [("suite-a", "regression", 10)])
        draft = build_run_plan(
            affected_agent_ids=["agent-1"],
            suite_inventory=inventory,
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.items[0].case_ids == []

    def test_multiple_affected_agents(self):
        """Suites from multiple affected agents are all included."""
        inventory = [
            *_make_inventory("agent-1", [("suite-a", "regression", 5)]),
            *_make_inventory("agent-2", [("suite-b", "smoke", 3)]),
        ]
        draft = build_run_plan(
            affected_agent_ids=["agent-1", "agent-2"],
            suite_inventory=inventory,
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.total_suites == 2
        assert draft.total_cases == 8


class TestNoAffectedAgents:
    def test_zero_items_plan(self):
        """No affected agents -> zero-item plan."""
        draft = build_run_plan(
            affected_agent_ids=[],
            suite_inventory=[],
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.total_suites == 0
        assert draft.total_cases == 0
        assert len(draft.items) == 0

    def test_low_confidence(self):
        """No affected agents -> low confidence."""
        draft = build_run_plan(
            affected_agent_ids=[],
            suite_inventory=[],
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.confidence == 0.2

    def test_honest_rationale(self):
        """Rationale explains why no suites were selected."""
        draft = build_run_plan(
            affected_agent_ids=[],
            suite_inventory=[],
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert "no affected agents" in draft.rationale.lower()

    def test_unknown_blast_radius(self):
        """No affected agents -> unknown blast radius."""
        draft = build_run_plan(
            affected_agent_ids=[],
            suite_inventory=[],
            classification_summary=_make_summary(["prompt_change"]),
        )
        assert draft.blast_radius == "unknown"


class TestPriority:
    def test_contract_change_is_high(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["contract_change"]),
        )
        assert draft.items[0].priority == "high"

    def test_prompt_change_is_high(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert draft.items[0].priority == "high"

    def test_unknown_is_high(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["unknown"], has_unknown=True),
        )
        assert draft.items[0].priority == "high"

    def test_model_provider_change_is_medium(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["model_provider_change"]),
        )
        assert draft.items[0].priority == "medium"

    def test_budget_change_is_medium(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["budget_economic_change"]),
        )
        assert draft.items[0].priority == "medium"

    def test_mixed_categories_highest_wins(self):
        """When both high and medium categories present, priority is high."""
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory,
            _make_summary(["budget_economic_change", "prompt_change"]),
        )
        assert draft.items[0].priority == "high"


class TestBlastRadius:
    def test_single_agent_narrow(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert draft.blast_radius == "narrow"

    def test_two_agents_medium(self):
        inventory = [
            *_make_inventory("agent-1", [("s1", "suite", 5)]),
            *_make_inventory("agent-2", [("s2", "suite", 3)]),
        ]
        draft = build_run_plan(
            ["agent-1", "agent-2"], inventory, _make_summary(["prompt_change"]),
        )
        assert draft.blast_radius == "medium"

    def test_four_agents_broad(self):
        inventory: list[SuiteInventoryItem] = []
        for i in range(4):
            inventory.extend(_make_inventory(f"agent-{i}", [(f"s{i}", "suite", 2)]))
        draft = build_run_plan(
            [f"agent-{i}" for i in range(4)], inventory,
            _make_summary(["prompt_change"]),
        )
        assert draft.blast_radius == "broad"

    def test_unknown_category_forces_broad(self):
        """unknown category -> broad blast radius even with 1 agent."""
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory,
            _make_summary(["unknown"], has_unknown=True),
        )
        assert draft.blast_radius == "broad"

    def test_runtime_dependency_forces_broad(self):
        """runtime_dependency_change -> broad even with 1 agent."""
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory,
            _make_summary(["runtime_dependency_change"]),
        )
        assert draft.blast_radius == "broad"


class TestConfidence:
    def test_high_confidence_when_all_agents_have_suites(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert draft.confidence == 0.8

    def test_lower_confidence_with_unknown(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory,
            _make_summary(["unknown"], has_unknown=True),
        )
        assert draft.confidence < 0.8

    def test_lower_confidence_with_runtime_dep(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory,
            _make_summary(["runtime_dependency_change"]),
        )
        assert draft.confidence < 0.8

    def test_lower_confidence_when_agent_has_no_suites(self):
        """Agent affected but has no test suites -> lower confidence."""
        draft = build_run_plan(
            ["agent-1"], [],  # no suites
            _make_summary(["prompt_change"]),
        )
        assert draft.confidence < 0.8
        assert "no test suites" in draft.rationale.lower()


class TestRationale:
    def test_mentions_agent_count(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert "1 affected agent" in draft.rationale

    def test_mentions_top_categories(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert "prompt_change" in draft.rationale

    def test_mentions_suite_count(self):
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert "1 suite" in draft.rationale

    def test_mentions_v1_limitation(self):
        """Selection reason mentions v1 targeting limitation."""
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert "v1" in draft.items[0].selection_reason.lower()
        assert "per-suite" in draft.items[0].selection_reason.lower() or \
               "per-case" in draft.items[0].selection_reason.lower()

    def test_mode_is_warn(self):
        """Mode is always 'warn' in this checkpoint."""
        inventory = _make_inventory("agent-1", [("s1", "suite", 5)])
        draft = build_run_plan(
            ["agent-1"], inventory, _make_summary(["prompt_change"]),
        )
        assert draft.mode == "warn"
