"""Tests for proactive scenario materializer."""

from __future__ import annotations

import pytest

from app.services.proactive.materializer import materialize_scenario


class TestMaterializerValidation:
    """Test that the materializer rejects non-materializable scenarios."""

    def test_rejects_non_materializable_draft(self):
        """Scenarios with materializable=False should raise ValueError."""
        from unittest.mock import MagicMock
        from uuid import uuid4

        import asyncio

        scenario = MagicMock()
        scenario.id = uuid4()
        scenario.org_id = uuid4()
        scenario.agent_id = uuid4()
        scenario.title = "Test"
        scenario.description = "Test desc"
        scenario.draft_case = {"materializable": False, "reason": "Not ready"}

        db = MagicMock()

        with pytest.raises(ValueError, match="Cannot materialize"):
            asyncio.run(materialize_scenario(db, scenario))

    def test_rejects_empty_captured_state(self):
        """Scenarios with empty captured_state should raise ValueError."""
        from unittest.mock import MagicMock
        from uuid import uuid4

        import asyncio

        scenario = MagicMock()
        scenario.id = uuid4()
        scenario.org_id = uuid4()
        scenario.agent_id = uuid4()
        scenario.draft_case = {"captured_state": {}}

        db = MagicMock()

        with pytest.raises(ValueError, match="no captured_state"):
            asyncio.run(materialize_scenario(db, scenario))


class TestDraftCaseMaterializable:
    """Test that materializable scenarios have the right shape."""

    def test_fault_replay_is_materializable(self):
        """Fault replay draft cases should be materializable."""
        from app.services.proactive.scenario_engine import (
            EvidenceContext,
            generate_scenarios,
        )

        ctx = EvidenceContext(
            org_id="org-1", agent_id="agent-1", agent_name="test",
            fault_taxonomy={
                "search_orders": [{"fault_type": "rate_limit", "frequency": 5, "parameters": {}}],
            },
            existing_case_trace_ids=[], existing_case_count=0,
            contract=None, open_issues=[],
            recent_traces=[{
                "trace_id": "tr-1", "status": "ok", "total_cost_usd": 0.01,
                "input_preview": "Help", "output_preview": "Done",
                "tool_calls": [{"tool_name": "search_orders", "status_code": 200, "latency_ms": 100}],
            }],
        )
        seeds = generate_scenarios(ctx)
        fault_seeds = [s for s in seeds if s.source_type == "fault_replay"]
        assert len(fault_seeds) > 0
        for s in fault_seeds:
            assert s.draft_case.get("materializable") is not False
            assert s.draft_case.get("captured_state")
            assert s.draft_case.get("chaos_config")

    def test_issue_regression_not_materializable(self):
        """Issue-based scenarios should be marked non-materializable."""
        from app.services.proactive.scenario_engine import (
            EvidenceContext,
            generate_scenarios,
        )

        ctx = EvidenceContext(
            org_id="org-1", agent_id="agent-1", agent_name="test",
            fault_taxonomy={}, existing_case_trace_ids=[], existing_case_count=0,
            contract=None,
            open_issues=[{"id": "iss-1", "title": "Fail", "severity": "high",
                         "evidence_summary": {"top_categories": ["prompt_change"]},
                         "affected_agent_ids": ["agent-1"]}],
            recent_traces=[{
                "trace_id": "tr-1", "status": "ok", "total_cost_usd": 0.01,
                "input_preview": "Help", "output_preview": "Done",
                "tool_calls": [],
            }],
        )
        seeds = generate_scenarios(ctx)
        issue_seeds = [s for s in seeds if s.source_type == "issue_regression"]
        assert len(issue_seeds) > 0
        for s in issue_seeds:
            assert s.draft_case.get("materializable") is False


class TestCaseIdFiltering:
    """Test that SuiteRunInput supports case_ids for scenario-scoped runs."""

    def test_suite_run_input_has_case_ids_field(self):
        """SuiteRunInput must support optional case_ids for scenario-scoped runs."""
        from app.workflows_shared import SuiteRunInput

        # Default: no case filter (full suite run)
        full_run = SuiteRunInput(org_id="o", suite_id="s", run_id="r", trigger="manual")
        assert full_run.case_ids is None

        # Scenario-scoped: specific case IDs
        scoped_run = SuiteRunInput(
            org_id="o", suite_id="s", run_id="r", trigger="proactive",
            case_ids=["case-1"],
        )
        assert scoped_run.case_ids == ["case-1"]
