"""Verifier registry — runs all registered verifiers independently.

Each verifier runs in isolation. A crash in one verifier produces an
error output but does not prevent other verifiers from running.
"""

from __future__ import annotations

import logging
import time

from app.services.verifiers.base import Verifier, VerifierContext, VerifierOutput

logger = logging.getLogger("tracq.verifiers")


class VerifierRegistry:
    """Pluggable registry of verdict verifiers.

    Each registered verifier runs independently against the same context.
    Results are collected and returned — the caller decides the aggregate verdict.
    """

    def __init__(self) -> None:
        self._verifiers: list[Verifier] = []

    def register(self, verifier: Verifier) -> None:
        """Add a verifier to the registry."""
        self._verifiers.append(verifier)
        logger.debug("Registered verifier: %s v%s", verifier.name, verifier.version)

    def run_all(self, ctx: VerifierContext) -> list[VerifierOutput]:
        """Run all registered verifiers and collect results.

        A crashed verifier produces an error output, not an exception.
        """
        results: list[VerifierOutput] = []

        for v in self._verifiers:
            start = time.monotonic()
            try:
                output = v.verify(ctx)
                output.duration_ms = int((time.monotonic() - start) * 1000)
                results.append(output)
            except Exception:
                duration = int((time.monotonic() - start) * 1000)
                logger.exception("Verifier %s v%s crashed", v.name, v.version)
                results.append(
                    VerifierOutput(
                        verifier_name=v.name,
                        verifier_version=v.version,
                        verdict="error",
                        confidence=0.0,
                        severity="error",
                        assertions=[
                            {
                                "name": f"{v.name}_crash",
                                "passed": False,
                                "description": f"Verifier {v.name} crashed during execution",
                                "expected": "verifier completes",
                                "actual": "verifier crashed",
                                "severity": "error",
                            }
                        ],
                        duration_ms=duration,
                        metadata={"error": "verifier_crashed"},
                    )
                )

        return results

    @property
    def verifier_count(self) -> int:
        return len(self._verifiers)
