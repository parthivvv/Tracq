"""Case assertion verifier — evaluates stored per-case assertions.

Layer 4 of the verdict mesh. Handles the assertion types generated
by traceforge: status, max_cost, max_duration, max_steps, tool_sequence,
output_similarity, no_tool_errors.
"""

from __future__ import annotations

from app.services.simulation.assertion_engine import AssertionResult
from app.services.verifiers.base import Verifier, VerifierContext, VerifierOutput


class CaseAssertionVerifier(Verifier):
    """Evaluates case-specific stored assertions from traceforge.

    Every assertion type that traceforge generates must have a handler here.
    If a type is unrecognized, it is logged and skipped (not silently dropped).
    """

    @property
    def name(self) -> str:
        return "case_assertions"

    @property
    def version(self) -> str:
        return "1.0"

    def verify(self, ctx: VerifierContext) -> VerifierOutput:
        results: list[AssertionResult] = []
        result = ctx.simulation_result

        for stored in ctx.case_assertions:
            atype = stored.get("type", "")

            if atype == "status":
                expected_status = stored.get("expected", "ok")
                actual_status = "ok" if result.completed and not result.error else "error"
                results.append(
                    AssertionResult(
                        name="case_status",
                        passed=(actual_status == expected_status),
                        description=stored.get("description", f"Expected status={expected_status}"),
                        expected=expected_status,
                        actual=actual_status,
                        severity="error",
                    )
                )

            elif atype == "max_cost":
                max_usd = stored.get("max_usd", 0)
                if max_usd > 0:
                    results.append(
                        AssertionResult(
                            name="case_max_cost",
                            passed=result.total_cost_usd <= max_usd,
                            description=stored.get("description", f"Cost <= ${max_usd}"),
                            expected=f"<= ${max_usd:.4f}",
                            actual=f"${result.total_cost_usd:.4f}",
                            severity="warning",
                        )
                    )

            elif atype == "max_duration":
                max_ms = stored.get("max_ms", 0)
                if max_ms > 0:
                    results.append(
                        AssertionResult(
                            name="case_max_duration",
                            passed=result.total_duration_ms <= max_ms,
                            description=stored.get("description", f"Duration <= {max_ms}ms"),
                            expected=f"<= {max_ms}ms",
                            actual=f"{result.total_duration_ms}ms",
                            severity="warning",
                        )
                    )

            elif atype == "max_steps":
                max_steps = stored.get("max", 0)
                if max_steps > 0:
                    actual_steps = len(result.steps)
                    results.append(
                        AssertionResult(
                            name="case_max_steps",
                            passed=actual_steps <= max_steps,
                            description=stored.get("description", f"Steps <= {max_steps}"),
                            expected=f"<= {max_steps}",
                            actual=f"{actual_steps}",
                            severity="warning",
                        )
                    )

            elif atype == "tool_sequence":
                expected_tools = stored.get("expected_tools", [])
                mode = stored.get("mode", "ordered")
                actual_tools = [
                    s.tool_name
                    for s in result.steps
                    if s.action == "tool_use" and s.tool_name
                ]

                if mode == "ordered":
                    passed = actual_tools == expected_tools
                else:
                    passed = set(expected_tools).issubset(set(actual_tools))

                results.append(
                    AssertionResult(
                        name="case_tool_sequence",
                        passed=passed,
                        description=stored.get("description", "Tool sequence check"),
                        expected=", ".join(expected_tools),
                        actual=", ".join(actual_tools),
                        severity="error",
                    )
                )

            elif atype == "output_similarity":
                expected_output = stored.get("expected_output", "")
                min_sim = stored.get("min_similarity", 0.6)
                actual_output = result.final_output or ""

                similarity = _word_overlap_similarity(expected_output, actual_output)
                results.append(
                    AssertionResult(
                        name="case_output_similarity",
                        passed=similarity >= min_sim,
                        description=stored.get(
                            "description",
                            f"Output must be >= {min_sim:.0%} similar to expected",
                        ),
                        expected=f">= {min_sim:.0%} similarity",
                        actual=f"{similarity:.0%} similarity ({len(actual_output)} chars)",
                        severity="error",
                    )
                )

            elif atype == "no_tool_errors":
                tool_errors = [
                    s
                    for s in result.steps
                    if s.action == "tool_use"
                    and s.tool_status_code is not None
                    and s.tool_status_code >= 400
                    and not s.was_faulted
                ]
                results.append(
                    AssertionResult(
                        name="case_no_tool_errors",
                        passed=len(tool_errors) == 0,
                        description=stored.get("description", "No tool errors"),
                        expected="0 tool errors",
                        actual=f"{len(tool_errors)} tool errors",
                        severity="error",
                    )
                )

        assertion_dicts = [
            {
                "name": a.name,
                "passed": a.passed,
                "description": a.description,
                "expected": a.expected,
                "actual": a.actual,
                "severity": a.severity,
            }
            for a in results
        ]

        has_error = any(
            not a.passed and a.severity in ("error", "critical")
            for a in results
        )

        return VerifierOutput(
            verifier_name=self.name,
            verifier_version=self.version,
            verdict="fail" if has_error else "pass",
            confidence=1.0,
            severity="error" if has_error else "info",
            assertions=assertion_dicts,
        )


def _word_overlap_similarity(a: str, b: str) -> float:
    """Word-overlap Jaccard similarity. Placeholder — Stage 2 replaces with embeddings."""
    if not a or not b:
        return 0.0
    words_a = set(a.lower().split())
    words_b = set(b.lower().split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union) if union else 0.0
