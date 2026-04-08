"""Enforcement policy evaluator — pure, deterministic.

No DB reads, no env reads, no feature flags, no framework globals.

This module does NOT decide raw risk (that's gate_engine.py).
It decides whether enforcement can escalate a risk outcome into
a block-capable result, or must conservatively downgrade.

Block mode requires ALL of:
1. Enforcement feature flag enabled (passed in as input)
2. Profile is block-eligible (from compatibility_profile evaluator)
3. False-positive metric snapshot exists and is fresh
4. Sample size meets minimum threshold
5. False-positive rate is below maximum threshold
6. The risk verdict warrants blocking (failed/errored runs on a supported profile)

If ANY prerequisite fails, the outcome is downgraded to a non-blocking
verdict (warn or manual_review). It is never silently downgraded to pass.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.services.change_intelligence.compatibility_profile import ProfileResult

# Categories that indicate uncertainty — never eligible for block
_UNCERTAINTY_CATEGORIES = frozenset({"unknown", "runtime_dependency_change"})

# Categories that are budget/economic only — never elevated to block
_BUDGET_ONLY_CATEGORIES = frozenset({"budget_economic_change"})


@dataclass(frozen=True)
class MetricSnapshot:
    """Structured representation of a false-positive metric snapshot."""

    exists: bool
    sample_size: int = 0
    false_positive_rate: float = 1.0  # default to worst case
    published_at: datetime | None = None
    policy_version: str = ""


@dataclass(frozen=True)
class EnforcementInput:
    """All inputs needed by the enforcement policy evaluator."""

    # Stage 3 risk verdict
    risk_verdict: str  # "pass", "warn", "manual_review", "error"

    # Change context
    top_categories: list[str]
    has_coverage: bool  # whether any suites were targeted and ran
    total_runs: int
    failed_runs: int
    error_runs: int

    # Compatibility profile
    profile: ProfileResult

    # False-positive metrics
    metric: MetricSnapshot

    # Policy config (passed in, not read from env)
    enforcement_enabled: bool
    min_sample_size: int
    max_fp_rate: float
    metric_freshness_hours: int
    policy_version: str
    evaluation_time: datetime  # current time for freshness check


@dataclass(frozen=True)
class EnforcementResult:
    """Output of the enforcement policy evaluator."""

    # The final verdict after enforcement policy is applied.
    # May be the original risk verdict (unchanged), or a downgraded one.
    final_verdict: str  # "pass", "warn", "manual_review", "block", "error"
    block_eligible: bool
    block_attempted: bool  # True if risk warranted block but was downgraded
    downgrade_reasons: list[str]
    policy_version: str


def evaluate_enforcement(input: EnforcementInput) -> EnforcementResult:
    """Evaluate whether the risk verdict can be enforced as a block.

    Returns the final verdict and full downgrade traceability.
    """
    # Pass-through: if risk verdict is pass or error, enforcement doesn't escalate
    if input.risk_verdict in ("pass", "error"):
        return EnforcementResult(
            final_verdict=input.risk_verdict,
            block_eligible=False,
            block_attempted=False,
            downgrade_reasons=[],
            policy_version=input.policy_version,
        )

    # Collect reasons why block would not be allowed
    downgrade_reasons: list[str] = []

    # Check enforcement prerequisites
    if not input.enforcement_enabled:
        downgrade_reasons.append("Enforcement feature flag is disabled.")

    if not input.profile.block_eligible:
        reason = input.profile.downgrade_reason or f"Tier {input.profile.tier} is not block-eligible."
        downgrade_reasons.append(f"Profile not block-eligible: {reason}")

    _check_metric_prerequisites(input, downgrade_reasons)
    _check_coverage_prerequisites(input, downgrade_reasons)
    _check_category_prerequisites(input, downgrade_reasons)

    # Determine if risk warrants a block attempt
    block_warranted = _is_block_warranted(input)

    if not block_warranted:
        # Risk doesn't warrant block — return original verdict unchanged
        return EnforcementResult(
            final_verdict=input.risk_verdict,
            block_eligible=len(downgrade_reasons) == 0,
            block_attempted=False,
            downgrade_reasons=[],
            policy_version=input.policy_version,
        )

    # Risk warrants block. Can we actually enforce it?
    if downgrade_reasons:
        # Cannot block — downgrade to the original risk verdict
        return EnforcementResult(
            final_verdict=input.risk_verdict,
            block_eligible=False,
            block_attempted=True,
            downgrade_reasons=downgrade_reasons,
            policy_version=input.policy_version,
        )

    # All prerequisites met — block is allowed
    return EnforcementResult(
        final_verdict="block",
        block_eligible=True,
        block_attempted=True,
        downgrade_reasons=[],
        policy_version=input.policy_version,
    )


def _is_block_warranted(input: EnforcementInput) -> bool:
    """Determine if the risk verdict warrants attempting a block.

    Only failed or errored runs on a real risk verdict warrant block.
    Budget-only warns, manual reviews, and uncertainty do not.
    """
    if input.risk_verdict not in ("warn", "manual_review"):
        return False

    # Failed or errored runs are the primary block trigger
    if input.failed_runs > 0 or input.error_runs > 0:
        return True

    return False


def _check_metric_prerequisites(
    input: EnforcementInput,
    reasons: list[str],
) -> None:
    """Check false-positive metric snapshot prerequisites.

    All conditions are required for block eligibility:
    - Snapshot must exist
    - published_at must be present (not None)
    - Snapshot must not be stale
    - Sample size must meet minimum
    - FP rate must be below threshold
    - Policy version must match the active policy version
    """
    if not input.metric.exists:
        reasons.append("No published false-positive metric snapshot available.")
        return

    # published_at is required — a snapshot without a timestamp is untrusted
    if input.metric.published_at is None:
        reasons.append("Metric snapshot has no published_at timestamp.")
        return

    # Policy version must match the active enforcement policy
    if input.metric.policy_version != input.policy_version:
        reasons.append(
            f"Metric snapshot policy version ({input.metric.policy_version!r}) "
            f"does not match active policy ({input.policy_version!r})."
        )

    if input.metric.sample_size < input.min_sample_size:
        reasons.append(
            f"Sample size ({input.metric.sample_size}) is below minimum "
            f"({input.min_sample_size})."
        )

    if input.metric.false_positive_rate > input.max_fp_rate:
        reasons.append(
            f"False-positive rate ({input.metric.false_positive_rate:.2%}) "
            f"exceeds maximum threshold ({input.max_fp_rate:.2%})."
        )

    age_hours = (
        input.evaluation_time - input.metric.published_at
    ).total_seconds() / 3600
    if age_hours > input.metric_freshness_hours:
        reasons.append(
            f"Metric snapshot is stale ({age_hours:.0f}h old, "
            f"max {input.metric_freshness_hours}h)."
        )


def _check_coverage_prerequisites(
    input: EnforcementInput,
    reasons: list[str],
) -> None:
    """Check coverage prerequisites."""
    if not input.has_coverage:
        reasons.append("No test suites were targeted or executed.")

    if input.total_runs == 0:
        reasons.append("Zero test runs completed.")


def _check_category_prerequisites(
    input: EnforcementInput,
    reasons: list[str],
) -> None:
    """Check category-based prerequisites."""
    cats = set(input.top_categories)

    if cats & _UNCERTAINTY_CATEGORIES:
        uncertainty = sorted(cats & _UNCERTAINTY_CATEGORIES)
        reasons.append(
            f"Uncertainty categories present: {', '.join(uncertainty)}. "
            f"Block requires confident classification."
        )

    # Budget/economic-only changes should not block
    if cats and cats <= _BUDGET_ONLY_CATEGORIES:
        reasons.append(
            "Changes are budget/economic-only. These do not warrant blocking."
        )
