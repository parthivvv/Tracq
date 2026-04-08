"""Default verifier registry factory.

Assembles the standard set of verifiers for the verdict mesh.
Stage 1: contract + baseline + case assertions.
Stage 2+: adds embedding similarity, LLM judge, human review.
"""

from __future__ import annotations

from app.services.verifiers.baseline_verifier import BaselineVerifier
from app.services.verifiers.case_assertion_verifier import CaseAssertionVerifier
from app.services.verifiers.contract_verifier import ContractVerifier
from app.services.verifiers.registry import VerifierRegistry


def build_default_registry() -> VerifierRegistry:
    """Build the default verifier registry with all Stage 1 verifiers."""
    registry = VerifierRegistry()
    registry.register(ContractVerifier())
    registry.register(BaselineVerifier())
    registry.register(CaseAssertionVerifier())
    return registry
