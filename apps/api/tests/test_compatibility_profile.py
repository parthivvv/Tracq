"""Tests for compatibility profile evaluator — pure unit tests."""

from __future__ import annotations

from app.services.change_intelligence.compatibility_profile import (
    ProfileInput,
    ProfileResult,
    evaluate_profile,
)


class TestTierABlockEligible:
    def test_tier_a_with_sufficient_fidelity(self):
        """Declared A + corroborating evidence + fidelity >= 98% -> block eligible."""
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, replay_fidelity=0.99,
        ))
        assert result.tier == "a"
        assert result.block_eligible is True
        assert result.fidelity_sufficient is True
        assert result.downgrade_reason == ""

    def test_tier_a_below_threshold(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, replay_fidelity=0.97,
        ))
        assert result.tier == "a"
        assert result.block_eligible is False
        assert result.fidelity_sufficient is False
        assert "98%" in result.downgrade_reason

    def test_tier_a_at_exact_threshold(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, replay_fidelity=0.98,
        ))
        assert result.block_eligible is True

    def test_tier_a_no_fidelity_but_corroborated(self):
        """Declared A with evidence but no fidelity -> tier A, not block eligible."""
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True,
        ))
        assert result.tier == "a"
        assert result.block_eligible is False
        assert result.fidelity_sufficient is None
        assert "not been measured" in result.downgrade_reason

    def test_tier_a_declaration_only_no_evidence(self):
        """Bare declaration without corroboration -> unknown."""
        result = evaluate_profile(ProfileInput(declared_tier="a"))
        assert result.tier == "unknown"
        assert result.block_eligible is False


class TestTierBBlockEligible:
    def test_tier_b_with_sufficient_fidelity(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True, replay_fidelity=0.96,
        ))
        assert result.tier == "b"
        assert result.block_eligible is True

    def test_tier_b_below_threshold(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True, replay_fidelity=0.94,
        ))
        assert result.tier == "b"
        assert result.block_eligible is False
        assert "95%" in result.downgrade_reason

    def test_tier_b_no_fidelity(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True,
        ))
        assert result.block_eligible is False

    def test_tier_b_declaration_only_no_evidence(self):
        """Bare B declaration without corroboration -> unknown."""
        result = evaluate_profile(ProfileInput(declared_tier="b"))
        assert result.tier == "unknown"
        assert result.block_eligible is False


class TestTierCNotEligible:
    def test_tier_c_not_block_eligible(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="c", is_workflow_agent=True, replay_fidelity=0.99,
        ))
        assert result.tier == "c"
        assert result.block_eligible is False
        assert "Tier C" in result.downgrade_reason

    def test_tier_c_declaration_only(self):
        """Bare C declaration without corroboration -> unknown."""
        result = evaluate_profile(ProfileInput(declared_tier="c"))
        assert result.tier == "unknown"


class TestTierDNotEligible:
    def test_tier_d_not_block_eligible(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="d", is_multi_agent=True, replay_fidelity=0.99,
        ))
        assert result.tier == "d"
        assert result.block_eligible is False
        assert "Tier D" in result.downgrade_reason

    def test_tier_d_declaration_only(self):
        """Bare D declaration without corroboration -> unknown."""
        result = evaluate_profile(ProfileInput(declared_tier="d"))
        assert result.tier == "unknown"


class TestUnknownTier:
    def test_missing_evidence_is_unknown(self):
        result = evaluate_profile(ProfileInput())
        assert result.tier == "unknown"
        assert result.block_eligible is False
        assert "Insufficient evidence" in result.downgrade_reason

    def test_no_declared_tier_no_evidence(self):
        result = evaluate_profile(ProfileInput(replay_fidelity=0.99))
        assert result.tier == "unknown"
        assert result.block_eligible is False

    def test_invalid_declared_tier(self):
        result = evaluate_profile(ProfileInput(declared_tier="x"))
        assert result.tier == "unknown"
        assert result.block_eligible is False


class TestContradictions:
    """Contradictions between declared tier and evidence -> unknown."""

    def test_declared_a_but_multi_agent(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, is_multi_agent=True,
        ))
        assert result.tier == "unknown"

    def test_declared_a_but_multi_turn(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, is_multi_turn=True,
        ))
        assert result.tier == "unknown"

    def test_declared_a_but_workflow(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="a", has_sync_tools_only=True, is_workflow_agent=True,
        ))
        assert result.tier == "unknown"

    def test_declared_b_but_multi_agent(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True, is_multi_agent=True,
        ))
        assert result.tier == "unknown"

    def test_declared_b_but_workflow(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True, is_workflow_agent=True,
        ))
        assert result.tier == "unknown"

    def test_declared_b_but_sync_only(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="b", is_multi_turn=True, has_sync_tools_only=True,
        ))
        assert result.tier == "unknown"

    def test_declared_c_but_multi_agent(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="c", is_workflow_agent=True, is_multi_agent=True,
        ))
        assert result.tier == "unknown"

    def test_declared_c_but_sync_only(self):
        result = evaluate_profile(ProfileInput(
            declared_tier="c", is_workflow_agent=True, has_sync_tools_only=True,
        ))
        assert result.tier == "unknown"


class TestInference:
    """Tier inferred from evidence alone (no declaration)."""

    def test_inferred_from_sync_tools(self):
        result = evaluate_profile(ProfileInput(has_sync_tools_only=True, replay_fidelity=0.99))
        assert result.tier == "a"
        assert result.block_eligible is True

    def test_inferred_from_multi_turn(self):
        result = evaluate_profile(ProfileInput(is_multi_turn=True, replay_fidelity=0.96))
        assert result.tier == "b"
        assert result.block_eligible is True

    def test_inferred_workflow_agent(self):
        result = evaluate_profile(ProfileInput(is_workflow_agent=True))
        assert result.tier == "c"
        assert result.block_eligible is False

    def test_inferred_multi_agent(self):
        result = evaluate_profile(ProfileInput(is_multi_agent=True))
        assert result.tier == "d"
        assert result.block_eligible is False
