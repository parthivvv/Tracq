"""Tests for enforcement policy evaluator — pure unit tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services.change_intelligence.compatibility_profile import ProfileResult
from app.services.change_intelligence.enforcement_policy import (
    EnforcementInput,
    EnforcementResult,
    MetricSnapshot,
    evaluate_enforcement,
)

_NOW = datetime(2026, 4, 2, 12, 0, 0, tzinfo=timezone.utc)


def _block_eligible_profile() -> ProfileResult:
    return ProfileResult(tier="a", block_eligible=True, fidelity_sufficient=True, downgrade_reason="")


def _ineligible_profile(tier: str = "c", reason: str = "Tier C") -> ProfileResult:
    return ProfileResult(tier=tier, block_eligible=False, fidelity_sufficient=None, downgrade_reason=reason)


def _unknown_profile() -> ProfileResult:
    return ProfileResult(tier="unknown", block_eligible=False, fidelity_sufficient=None, downgrade_reason="Unknown")


def _healthy_metric() -> MetricSnapshot:
    return MetricSnapshot(
        exists=True,
        sample_size=100,
        false_positive_rate=0.005,
        published_at=_NOW - timedelta(hours=24),
        policy_version="4a-v1",
    )


def _base_input(**overrides) -> EnforcementInput:
    defaults = dict(
        risk_verdict="warn",
        top_categories=["prompt_change"],
        has_coverage=True,
        total_runs=2,
        failed_runs=1,
        error_runs=0,
        profile=_block_eligible_profile(),
        metric=_healthy_metric(),
        enforcement_enabled=True,
        min_sample_size=50,
        max_fp_rate=0.01,
        metric_freshness_hours=168,
        policy_version="4a-v1",
        evaluation_time=_NOW,
    )
    defaults.update(overrides)
    return EnforcementInput(**defaults)


class TestBlockAllowed:
    def test_strong_supported_profile_with_healthy_metrics(self):
        """All prerequisites met + failed runs -> block allowed."""
        result = evaluate_enforcement(_base_input())
        assert result.final_verdict == "block"
        assert result.block_eligible is True
        assert result.block_attempted is True
        assert result.downgrade_reasons == []


class TestMissingMetric:
    def test_no_metric_downgrades(self):
        result = evaluate_enforcement(_base_input(
            metric=MetricSnapshot(exists=False),
        ))
        assert result.final_verdict == "warn"
        assert result.block_attempted is True
        assert any("No published" in r for r in result.downgrade_reasons)

    def test_metric_without_published_at_downgrades(self):
        """Metric exists but has no timestamp -> untrusted -> downgrade."""
        result = evaluate_enforcement(_base_input(
            metric=MetricSnapshot(
                exists=True, sample_size=100, false_positive_rate=0.005,
                published_at=None, policy_version="4a-v1",
            ),
        ))
        assert result.final_verdict == "warn"
        assert any("no published_at" in r.lower() for r in result.downgrade_reasons)


class TestPolicyVersionMismatch:
    def test_mismatched_policy_version_downgrades(self):
        """Metric published under old policy version -> downgrade."""
        old_version_metric = MetricSnapshot(
            exists=True, sample_size=100, false_positive_rate=0.005,
            published_at=_NOW - timedelta(hours=24), policy_version="3-old",
        )
        result = evaluate_enforcement(_base_input(
            metric=old_version_metric,
            policy_version="4a-v1",
        ))
        assert result.final_verdict == "warn"
        assert any("policy version" in r.lower() for r in result.downgrade_reasons)


class TestStaleMetric:
    def test_stale_metric_downgrades(self):
        stale = MetricSnapshot(
            exists=True, sample_size=100, false_positive_rate=0.005,
            published_at=_NOW - timedelta(hours=200),  # > 168h
        )
        result = evaluate_enforcement(_base_input(metric=stale))
        assert result.final_verdict == "warn"
        assert any("stale" in r.lower() for r in result.downgrade_reasons)


class TestSampleTooSmall:
    def test_small_sample_downgrades(self):
        small = MetricSnapshot(
            exists=True, sample_size=10, false_positive_rate=0.005,
            published_at=_NOW - timedelta(hours=24),
        )
        result = evaluate_enforcement(_base_input(metric=small))
        assert result.final_verdict == "warn"
        assert any("Sample size" in r for r in result.downgrade_reasons)


class TestFPRateTooHigh:
    def test_high_fp_rate_downgrades(self):
        high_fp = MetricSnapshot(
            exists=True, sample_size=100, false_positive_rate=0.05,
            published_at=_NOW - timedelta(hours=24),
        )
        result = evaluate_enforcement(_base_input(metric=high_fp))
        assert result.final_verdict == "warn"
        assert any("exceeds" in r.lower() for r in result.downgrade_reasons)


class TestUncertaintyCategory:
    def test_unknown_category_downgrades(self):
        result = evaluate_enforcement(_base_input(
            top_categories=["unknown", "prompt_change"],
        ))
        assert result.final_verdict == "warn"
        assert any("Uncertainty" in r for r in result.downgrade_reasons)

    def test_runtime_dependency_downgrades(self):
        result = evaluate_enforcement(_base_input(
            top_categories=["runtime_dependency_change"],
        ))
        assert result.final_verdict == "warn"
        assert any("Uncertainty" in r for r in result.downgrade_reasons)


class TestZeroCoverage:
    def test_no_coverage_downgrades(self):
        result = evaluate_enforcement(_base_input(
            has_coverage=False, total_runs=0, failed_runs=0,
        ))
        assert result.final_verdict == "warn"
        assert result.block_eligible is False


class TestBudgetOnly:
    def test_budget_only_stays_warn(self):
        result = evaluate_enforcement(_base_input(
            top_categories=["budget_economic_change"],
        ))
        assert result.final_verdict == "warn"
        assert any("budget" in r.lower() for r in result.downgrade_reasons)


class TestOrchestrationError:
    def test_error_verdict_stays_error(self):
        result = evaluate_enforcement(_base_input(risk_verdict="error"))
        assert result.final_verdict == "error"
        assert result.block_attempted is False


class TestPassVerdictUnchanged:
    def test_pass_stays_pass(self):
        result = evaluate_enforcement(_base_input(
            risk_verdict="pass", failed_runs=0,
        ))
        assert result.final_verdict == "pass"
        assert result.block_attempted is False


class TestEnforcementDisabled:
    def test_flag_off_downgrades(self):
        result = evaluate_enforcement(_base_input(enforcement_enabled=False))
        assert result.final_verdict == "warn"
        assert any("disabled" in r.lower() for r in result.downgrade_reasons)


class TestUnsupportedProfile:
    def test_tier_c_not_blocked(self):
        result = evaluate_enforcement(_base_input(
            profile=_ineligible_profile("c", "Tier C not eligible"),
        ))
        assert result.final_verdict == "warn"
        assert result.block_eligible is False

    def test_tier_d_not_blocked(self):
        result = evaluate_enforcement(_base_input(
            profile=_ineligible_profile("d", "Tier D not eligible"),
        ))
        assert result.final_verdict == "warn"

    def test_unknown_profile_not_blocked(self):
        result = evaluate_enforcement(_base_input(
            profile=_unknown_profile(),
        ))
        assert result.final_verdict == "warn"


class TestNoBlockWarrant:
    def test_warn_with_no_failures_stays_warn(self):
        """Warn from category trigger, but no failed/errored runs -> block not warranted."""
        result = evaluate_enforcement(_base_input(
            risk_verdict="warn",
            failed_runs=0,
            error_runs=0,
            top_categories=["contract_change"],
        ))
        assert result.final_verdict == "warn"
        assert result.block_attempted is False

    def test_manual_review_with_no_failures_stays_manual_review(self):
        result = evaluate_enforcement(_base_input(
            risk_verdict="manual_review",
            failed_runs=0,
            error_runs=0,
        ))
        assert result.final_verdict == "manual_review"
        assert result.block_attempted is False
