"""Compatibility profile evaluator — pure, deterministic.

No DB reads, no env reads, no feature flags, no framework globals.

Evaluates an agent's compatibility tier and whether it is structurally
eligible for block-mode enforcement based on measured evidence.

Tier definitions (aligned with ARCHITECTURE.md):
- Tier A: sync tool agents, replay fidelity >= 98%, block-eligible
- Tier B: multi-turn assistants, replay fidelity >= 95%, block-eligible only if fidelity passes
- Tier C: workflow agents, warn-default, NOT block-eligible
- Tier D: multi-agent systems, warn-only, NOT block-eligible
- Unknown: insufficient evidence, NOT block-eligible

Conservative classification rules:
- If evidence is missing or incomplete, classify as UNKNOWN
- Never classify upward on weak evidence
- If fidelity is below threshold for a tier, that tier is NOT block-eligible
"""

from __future__ import annotations

from dataclasses import dataclass

# Replay fidelity thresholds for block eligibility per tier
_FIDELITY_THRESHOLD_A = 0.98
_FIDELITY_THRESHOLD_B = 0.95


@dataclass(frozen=True)
class ProfileInput:
    """Structured input for profile evaluation.

    All fields are optional. Missing fields degrade the evaluation
    toward UNKNOWN / not-block-eligible.
    """

    declared_tier: str | None = None  # "a", "b", "c", "d", or None
    replay_fidelity: float | None = None  # 0.0-1.0, or None if not measured
    has_sync_tools_only: bool | None = None
    is_multi_turn: bool | None = None
    is_workflow_agent: bool | None = None
    is_multi_agent: bool | None = None


@dataclass(frozen=True)
class ProfileResult:
    """Output of the compatibility profile evaluation."""

    tier: str  # "a", "b", "c", "d", "unknown"
    block_eligible: bool
    fidelity_sufficient: bool | None  # None if fidelity was not provided
    downgrade_reason: str  # Empty if no downgrade occurred


def evaluate_profile(input: ProfileInput) -> ProfileResult:
    """Evaluate a compatibility profile from structured evidence.

    Returns the tier and block eligibility. Conservative:
    missing evidence always degrades toward unknown/ineligible.
    """
    tier = _classify_tier(input)
    fidelity_sufficient = _check_fidelity(tier, input.replay_fidelity)
    block_eligible = _is_block_eligible(tier, fidelity_sufficient)
    downgrade_reason = _build_downgrade_reason(tier, input, fidelity_sufficient)

    return ProfileResult(
        tier=tier,
        block_eligible=block_eligible,
        fidelity_sufficient=fidelity_sufficient,
        downgrade_reason=downgrade_reason,
    )


def _classify_tier(input: ProfileInput) -> str:
    """Classify tier from evidence. Conservative: unknown if unproven.

    A declared_tier is NOT authoritative on its own. It must be
    corroborated by at least one matching evidence field.
    A declaration without corroboration degrades to unknown.
    A declaration contradicted by evidence degrades to unknown.
    """
    # First, try to infer purely from evidence (most trustworthy)
    inferred = _infer_from_evidence(input)

    if input.declared_tier:
        declared = input.declared_tier.lower()
        if declared not in ("a", "b", "c", "d"):
            return "unknown"

        # Check for contradictions between declaration and evidence
        if _has_contradiction(declared, input):
            return "unknown"

        # Declaration must be corroborated by at least one evidence field.
        # A bare declaration without any evidence is not trusted.
        if not _has_corroboration(declared, input):
            return "unknown"

        return declared

    # No declaration — use inferred tier or unknown
    return inferred


def _infer_from_evidence(input: ProfileInput) -> str:
    """Infer tier purely from evidence fields. Most conservative wins."""
    if input.is_multi_agent is True:
        return "d"
    if input.is_workflow_agent is True:
        return "c"
    if input.is_multi_turn is True:
        return "b"
    if input.has_sync_tools_only is True:
        return "a"
    return "unknown"


def _has_corroboration(declared: str, input: ProfileInput) -> bool:
    """Check if at least one evidence field supports the declared tier."""
    if declared == "a":
        return input.has_sync_tools_only is True
    if declared == "b":
        return input.is_multi_turn is True
    if declared == "c":
        return input.is_workflow_agent is True
    if declared == "d":
        return input.is_multi_agent is True
    return False


def _has_contradiction(declared: str, input: ProfileInput) -> bool:
    """Check if any evidence field contradicts the declared tier."""
    if declared == "a":
        if input.is_multi_agent is True:
            return True
        if input.is_multi_turn is True:
            return True
        if input.is_workflow_agent is True:
            return True
    if declared == "b":
        if input.is_multi_agent is True:
            return True
        if input.is_workflow_agent is True:
            return True
        if input.has_sync_tools_only is True:
            return True
    if declared == "c":
        if input.is_multi_agent is True:
            return True
        if input.has_sync_tools_only is True:
            return True
    # Tier D has no upward contradictions
    return False
    return "unknown"


def _check_fidelity(tier: str, fidelity: float | None) -> bool | None:
    """Check if replay fidelity meets the threshold for the tier.

    Returns None if fidelity is not provided.
    """
    if fidelity is None:
        return None

    if tier == "a":
        return fidelity >= _FIDELITY_THRESHOLD_A
    if tier == "b":
        return fidelity >= _FIDELITY_THRESHOLD_B
    # Tiers C, D, unknown: fidelity doesn't affect block eligibility
    # (they're never block-eligible), but we still report the check
    return fidelity >= _FIDELITY_THRESHOLD_B


def _is_block_eligible(tier: str, fidelity_sufficient: bool | None) -> bool:
    """Determine if the profile is structurally eligible for block mode.

    Block-eligible requires:
    - Tier A or B
    - Fidelity measured and sufficient for that tier
    """
    if tier not in ("a", "b"):
        return False
    if fidelity_sufficient is None:
        # Fidelity not measured — cannot prove eligibility
        return False
    return fidelity_sufficient


def _build_downgrade_reason(
    tier: str,
    input: ProfileInput,
    fidelity_sufficient: bool | None,
) -> str:
    """Explain why block eligibility was denied, if applicable."""
    if tier == "unknown":
        return "Insufficient evidence to classify compatibility tier."
    if tier in ("c", "d"):
        return f"Tier {tier.upper()} is not block-eligible by policy."
    if fidelity_sufficient is None:
        return "Replay fidelity has not been measured for this agent."
    if not fidelity_sufficient:
        threshold = _FIDELITY_THRESHOLD_A if tier == "a" else _FIDELITY_THRESHOLD_B
        return (
            f"Replay fidelity ({input.replay_fidelity:.2%}) is below the "
            f"required threshold ({threshold:.0%}) for Tier {tier.upper()}."
        )
    return ""
