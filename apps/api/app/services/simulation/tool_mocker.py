"""Tool mock layer for agent simulation.

Intercepts tool calls from the LLM and returns captured or faulted responses.
Matches responses by TOOL NAME (not step index) so that when the agent
makes different routing decisions under fault injection, it still gets
the correct mock response for each tool.
"""

from __future__ import annotations

import copy
import json
import random
from dataclasses import dataclass
from typing import Any

from app.services.simulation.fault_injector import FaultInjector
from app.services.simulation.types import FaultSpec


@dataclass
class ToolMockResponse:
    tool_output: dict[str, Any]
    status_code: int = 200
    was_faulted: bool = False
    fault_type: str | None = None
    matched_trajectory: bool = True


class ToolMocker:
    """Intercepts tool calls and returns captured or faulted responses.

    Matching strategy:
    1. Find an UNUSED trajectory entry with the same tool_name
    2. If no match by name, return a synthetic unmatched response
    3. Check fault specs by tool_name first, then by call index

    This ensures the agent gets the right mock data even when it
    makes different routing decisions than the captured trajectory.
    """

    def __init__(
        self,
        captured_trajectory: list[dict[str, Any]],
        fault_specs: list[FaultSpec] | None = None,
        seed: int | None = None,
    ):
        self._trajectory = captured_trajectory
        self._used_entry_ids: set[int] = set()
        self._call_count = 0

        # Build fault maps: by tool name and by step index
        self._fault_by_name: dict[str, FaultSpec] = {}
        self._fault_by_step: dict[int, FaultSpec] = {}
        if fault_specs:
            for fs in fault_specs:
                if fs.tool_name:
                    self._fault_by_name[fs.tool_name] = fs
                else:
                    self._fault_by_step[fs.step] = fs

        self._rng = random.Random(seed)
        self._injector = FaultInjector(self._rng)

    def handle_tool_call(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> ToolMockResponse:
        """Handle a tool call from the LLM."""
        call_idx = self._call_count
        self._call_count += 1

        # Find captured response by tool name + input similarity
        captured, matched = self._find_captured_response(tool_name, tool_input)

        # Check for fault: tool name takes priority, then step index
        fault_spec = self._fault_by_name.get(tool_name) or self._fault_by_step.get(call_idx)

        if fault_spec:
            faulted_response, status_code = self._injector.inject(
                captured,
                fault_spec.fault_type,
                fault_spec.parameters,
            )
            return ToolMockResponse(
                tool_output=faulted_response,
                status_code=status_code,
                was_faulted=True,
                fault_type=fault_spec.fault_type.value,
                matched_trajectory=matched,
            )

        return ToolMockResponse(
            tool_output=copy.deepcopy(captured),
            status_code=200,
            matched_trajectory=matched,
        )

    def _find_captured_response(
        self,
        tool_name: str,
        tool_input: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Find the best matching captured response for this tool call.

        Matching strategy:
        1. Filter to unused entries with matching tool_name
        2. If only one match → use it (fast path)
        3. If multiple matches → score by input similarity, pick best
        4. If no match → return unmatched synthetic response

        This handles repeated calls to the same tool with different args:
        search("foo") and search("bar") get their correct responses.
        """
        candidates = []
        for entry in self._trajectory:
            entry_id = id(entry)
            if entry_id in self._used_entry_ids:
                continue
            if entry.get("tool_name", "") == tool_name:
                candidates.append(entry)

        if not candidates:
            return (
                {
                    "_unmatched": True,
                    "tool": tool_name,
                    "message": "No captured response",
                },
                False,
            )

        # Fast path: single candidate
        if len(candidates) == 1 or not tool_input:
            best = candidates[0]
        else:
            # Score each candidate by input similarity
            input_str = json.dumps(tool_input, sort_keys=True, default=str)
            best = candidates[0]
            best_score = -1.0

            for entry in candidates:
                captured_input = entry.get("input_data", {})
                if isinstance(captured_input, str):
                    captured_str = captured_input
                else:
                    captured_str = json.dumps(captured_input, sort_keys=True, default=str)

                score = _input_similarity(input_str, captured_str)
                if score > best_score:
                    best_score = score
                    best = entry

        self._used_entry_ids.add(id(best))
        response = best.get(
            "expected_output",
            best.get("output_data", {}),
        )
        return (response, True)

    @property
    def total_calls(self) -> int:
        return self._call_count


def _input_similarity(a: str, b: str) -> float:
    """Score similarity between two JSON-serialized tool inputs.

    Uses normalized key overlap + value token overlap.
    Fast, no external deps, works well for structured tool inputs.
    """
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0

    # Token-level Jaccard similarity on the serialized strings
    tokens_a = set(a.lower().split())
    tokens_b = set(b.lower().split())
    if not tokens_a or not tokens_b:
        return 0.0

    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b
    return len(intersection) / len(union)
