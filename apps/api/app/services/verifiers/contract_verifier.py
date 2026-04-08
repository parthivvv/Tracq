"""Contract verifier — deterministic policy checks.

Layer 1 of the verdict mesh. Zero false positives because checks are
purely deterministic against a declared contract: unauthorized tools,
permission violations, budget overruns, infinite loops, rate limits.
"""

from __future__ import annotations

from app.services.simulation.contract_validator import (
    validate_simulation,
    violations_to_assertions,
)
from app.services.verifiers.base import Verifier, VerifierContext, VerifierOutput


class ContractVerifier(Verifier):
    """Deterministic contract enforcement verifier.

    Checks every simulation step against the agent's declared contract.
    Only runs if a contract is available (otherwise skips).
    """

    @property
    def name(self) -> str:
        return "contract"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        if not ctx.contract:
            return VerifierOutput(
                verifier_name=self.name,
                verifier_version=self.version,
                verdict="skip",
                confidence=1.0,
                severity="info",
                assertions=[
                    {
                        "name": "contract_skip",
                        "passed": True,
                        "description": "No enforced contract — skipping contract checks",
                        "expected": "contract available",
                        "actual": "no contract",
                        "severity": "info",
                    }
                ],
            )

        violations = validate_simulation(ctx.simulation_result, ctx.contract)
        assertion_dicts = violations_to_assertions(violations)

        has_blocking = any(
            v.severity in ("critical", "error") for v in violations
        )

        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict="fail" if has_blocking else "pass",
            confidence=1.0,
            severity="critical" if has_blocking else "info",
            assertions=assertion_dicts,
        )
