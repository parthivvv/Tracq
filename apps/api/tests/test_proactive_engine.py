"""Tests for the proactive scenario engine — pure unit tests."""

from __future__ import annotations

from app.services.proactive.scenario_engine import (
    EvidenceContext,
    ScenarioSeed,
    generate_scenarios,
)


def _base_ctx(**overrides) -> EvidenceContext:
    defaults = dict(
        org_id="org-1",
        agent_id="agent-1",
        agent_name="test-agent",
        fault_taxonomy={
            "search_orders": [
                {"fault_type": "rate_limit", "frequency": 10, "parameters": {"retry_after_s": 30}},
            ],
            "get_customer": [
                {"fault_type": "timeout", "frequency": 3, "parameters": {}},
            ],
        },
        existing_case_trace_ids=["tr-1", "tr-2"],
        existing_case_count=2,
        contract={
            "tools": [
                {"name": "search_orders", "rate_limit": 50, "permissions": ["read"]},
                {"name": "get_customer", "permissions": ["read"]},
            ],
        },
        open_issues=[],
        recent_traces=[
            {
                "trace_id": "tr-1",
                "status": "ok",
                "total_cost_usd": 0.02,
                "input_preview": "Help with order #1001",
                "output_preview": "I resolved your issue.",
                "tool_calls": [
                    {"tool_name": "search_orders", "status_code": 200, "latency_ms": 100},
                    {"tool_name": "get_customer", "status_code": 200, "latency_ms": 150},
                ],
            },
        ],
    )
    defaults.update(overrides)
    return EvidenceContext(**defaults)


class TestFaultReplayScenarios:
    def test_generates_from_fault_taxonomy(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        fault_seeds = [s for s in seeds if s.source_type == "fault_replay"]
        assert len(fault_seeds) >= 2  # search_orders + get_customer
        for s in fault_seeds:
            assert s.evidence_refs
            assert "fault_taxonomy" in s.evidence_refs

    def test_no_empty_evidence(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        for s in seeds:
            assert s.evidence_refs, f"Scenario '{s.title}' has empty evidence"

    def test_risk_score_increases_with_frequency(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        fault_seeds = [s for s in seeds if s.source_type == "fault_replay"]
        # search_orders has frequency=10 (higher risk), get_customer has frequency=3
        so_seed = next((s for s in fault_seeds if "search_orders" in s.title), None)
        gc_seed = next((s for s in fault_seeds if "get_customer" in s.title), None)
        if so_seed and gc_seed:
            assert so_seed.risk_score >= gc_seed.risk_score


class TestNoEvidenceDowngrade:
    def test_empty_taxonomy_and_no_contract_uses_fallback(self):
        """With no fault taxonomy, no issues, and no contract, static fallback is used."""
        ctx = _base_ctx(fault_taxonomy={}, open_issues=[], contract=None,
                        existing_case_count=0, existing_case_trace_ids=[])
        seeds = generate_scenarios(ctx)
        assert len(seeds) > 0
        assert any(s.source_type == "static_fallback" for s in seeds)

    def test_fallback_has_evidence(self):
        ctx = _base_ctx(fault_taxonomy={}, open_issues=[], contract=None)
        seeds = generate_scenarios(ctx)
        for s in seeds:
            assert s.evidence_refs

    def test_fallback_has_low_risk(self):
        ctx = _base_ctx(fault_taxonomy={}, open_issues=[], contract=None)
        seeds = generate_scenarios(ctx)
        for s in seeds:
            if s.source_type == "static_fallback":
                assert s.risk_score <= 0.4


class TestIssueRegression:
    def test_generates_from_open_issues(self):
        ctx = _base_ctx(open_issues=[
            {"id": "iss-1", "title": "Rate limit failure", "severity": "high",
             "evidence_summary": {"top_categories": ["prompt_change"]},
             "affected_agent_ids": ["agent-1"]},
        ])
        seeds = generate_scenarios(ctx)
        issue_seeds = [s for s in seeds if s.source_type == "issue_regression"]
        assert len(issue_seeds) >= 1
        assert "iss-1" in str(issue_seeds[0].evidence_refs)


class TestContractGuardrail:
    def test_generates_from_contract_rate_limits(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        contract_seeds = [s for s in seeds if s.source_type == "contract_guardrail"]
        assert len(contract_seeds) >= 1
        assert "rate_limit" in str(contract_seeds[0].evidence_refs)


class TestDiffTriggered:
    def test_prompt_change_generates_scenario(self):
        ctx = _base_ctx(change_categories=["prompt_change"])
        seeds = generate_scenarios(ctx)
        diff_seeds = [s for s in seeds if s.source_type == "diff_triggered"]
        assert len(diff_seeds) >= 1
        assert "prompt" in diff_seeds[0].title.lower()

    def test_no_diff_without_change_categories(self):
        ctx = _base_ctx(change_categories=None)
        seeds = generate_scenarios(ctx)
        diff_seeds = [s for s in seeds if s.source_type == "diff_triggered"]
        assert len(diff_seeds) == 0


class TestMultiTurnDowngrade:
    def test_multi_turn_lowers_risk(self):
        ctx_single = _base_ctx(is_multi_turn=False)
        ctx_multi = _base_ctx(is_multi_turn=True)
        seeds_single = generate_scenarios(ctx_single)
        seeds_multi = generate_scenarios(ctx_multi)
        # Multi-turn fault_replay should have lower risk
        ft_single = [s for s in seeds_single if s.source_type == "fault_replay"]
        ft_multi = [s for s in seeds_multi if s.source_type == "fault_replay"]
        if ft_single and ft_multi:
            assert ft_multi[0].risk_score < ft_single[0].risk_score


class TestDraftCaseShape:
    def test_fault_replay_has_chaos_config(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        fault_seeds = [s for s in seeds if s.source_type == "fault_replay"]
        for s in fault_seeds:
            if s.draft_case:
                assert "chaos_config" in s.draft_case
                assert "targeted_faults" in s.draft_case["chaos_config"]

    def test_draft_case_has_captured_state(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        for s in seeds:
            if s.draft_case and s.draft_case.get("captured_state"):
                assert "input_preview" in s.draft_case["captured_state"] or \
                       "trace_id" in s.draft_case["captured_state"]


class TestDedup:
    def test_no_duplicate_titles(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        titles = [s.title for s in seeds]
        assert len(titles) == len(set(titles))


class TestOrdering:
    def test_sorted_by_risk_descending(self):
        ctx = _base_ctx()
        seeds = generate_scenarios(ctx)
        for i in range(len(seeds) - 1):
            assert seeds[i].risk_score >= seeds[i + 1].risk_score
