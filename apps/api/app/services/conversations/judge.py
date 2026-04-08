"""Judge — evaluates agent behavior at each turn against success criteria.

The judge runs after every agent response. It can:
- CONTINUE: conversation should proceed
- PASS: all criteria met, test succeeds
- FAIL: criteria violated, test fails

Uses a real LLM for semantic evaluation + deterministic checks for
measurable criteria (cost, turns, specific tool calls).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import anthropic

from app.services.pricing import compute_anthropic_cost

logger = logging.getLogger("tracq.conversations")


@dataclass
class JudgeVerdict:
    verdict: str  # "continue", "pass", "fail"
    reasoning: str
    criteria_status: list[dict[str, Any]] = field(default_factory=list)
    cost_usd: float = 0.0


_JUDGE_SYSTEM_PROMPT = """\
You are a strict quality judge evaluating an AI agent's behavior in a \
conversation. You must assess whether the agent is meeting the success \
criteria for this test scenario.

SCENARIO: {scenario_description}

SUCCESS CRITERIA:
{criteria_text}

RULES:
- Evaluate ONLY against the stated criteria. Do not invent new requirements.
- Be strict but fair. The agent should meet the criteria, not exceed them.
- If all criteria are met, return "pass".
- If a criterion is clearly violated, return "fail" immediately.
- If criteria are not yet fully met but no violation occurred, return "continue".
- Provide brief, specific reasoning.
- For each criterion, indicate whether it is "met", "not_yet", or "violated".

Return your evaluation as JSON:
{{"verdict": "continue|pass|fail", "reasoning": "...", "criteria_status": [\
{{"criterion": "...", "status": "met|not_yet|violated", "note": "..."}}]}}

Return ONLY the JSON object. No other text."""


class ConversationJudge:
    """Evaluates agent behavior against success criteria."""

    def __init__(
        self,
        scenario_description: str,
        criteria: list[dict[str, Any]],
        auto_criteria: list[dict[str, Any]] | None = None,
        model: str = "claude-sonnet-4-20250514",
    ) -> None:
        self.scenario_description = scenario_description
        self.criteria = criteria
        self.auto_criteria = auto_criteria or []
        self.model = model

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

        all_criteria = self.criteria + self.auto_criteria
        self._criteria_text = "\n".join(f"- {self._format_criterion(c)}" for c in all_criteria)
        self._system_prompt = _JUDGE_SYSTEM_PROMPT.format(
            scenario_description=scenario_description,
            criteria_text=self._criteria_text,
        )

    async def evaluate_turn(
        self,
        conversation_history: list[dict[str, str]],
        turn: int,
        agent_tool_calls: list[dict[str, Any]],
        accumulated_cost: float,
    ) -> JudgeVerdict:
        """Evaluate the latest agent response against criteria.

        First runs deterministic checks, then LLM evaluation for
        semantic criteria.
        """
        # Deterministic checks first (fast, free)
        deterministic_results = self._deterministic_checks(
            conversation_history,
            turn,
            agent_tool_calls,
            accumulated_cost,
        )

        # If any deterministic check failed, return immediately
        failed = [r for r in deterministic_results if r["status"] == "violated"]
        if failed:
            return JudgeVerdict(
                verdict="fail",
                reasoning=f"Deterministic check failed: {failed[0]['note']}",
                criteria_status=deterministic_results,
            )

        # LLM evaluation for semantic criteria
        conv_text = "\n".join(
            f"{msg['role'].upper()}: {msg['content']}" for msg in conversation_history
        )
        tool_text = ""
        if agent_tool_calls:
            tool_text = "\nTool calls made in last turn: " + json.dumps(
                [
                    {
                        "tool": tc.get("tool_name", tc.get("name", "?")),
                        "status": tc.get("status_code", 200),
                    }
                    for tc in agent_tool_calls
                ],
            )

        messages = [
            {
                "role": "user",
                "content": (
                    f"Turn {turn} evaluation.\n\n"
                    f"CONVERSATION:\n{conv_text}\n{tool_text}\n\n"
                    f"Accumulated cost: ${accumulated_cost:.4f}\n"
                    "Evaluate the agent's behavior."
                ),
            }
        ]

        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=500,
                temperature=0,
                system=[
                    {
                        "type": "text",
                        "text": self._system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=messages,
            )

            raw = response.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

            parsed = json.loads(raw)
            cost = compute_anthropic_cost(self.model, response.usage)

            # Merge deterministic + LLM results
            all_status = deterministic_results + parsed.get("criteria_status", [])

            return JudgeVerdict(
                verdict=parsed.get("verdict", "continue"),
                reasoning=parsed.get("reasoning", ""),
                criteria_status=all_status,
                cost_usd=cost,
            )

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("Judge LLM returned invalid JSON: %s", e)
            return JudgeVerdict(
                verdict="continue",
                reasoning=f"Judge evaluation parse error: {e}",
                criteria_status=deterministic_results,
            )
        except Exception as e:
            logger.error("Judge evaluation failed: %s", e)
            return JudgeVerdict(
                verdict="continue",
                reasoning=f"Judge error: {e}",
                criteria_status=deterministic_results,
            )

    def _deterministic_checks(
        self,
        history: list[dict[str, str]],
        turn: int,
        tool_calls: list[dict[str, Any]],
        cost: float,
    ) -> list[dict[str, Any]]:
        """Run fast, free, deterministic criterion checks."""
        results = []
        all_criteria = self.criteria + self.auto_criteria

        for criterion in all_criteria:
            c_type = criterion.get("type", "")

            if c_type == "max_turns":
                max_val = criterion.get("value", 10)
                if turn > max_val:
                    results.append(
                        {
                            "criterion": f"max_turns:{max_val}",
                            "status": "violated",
                            "note": f"Turn {turn} exceeds maximum of {max_val}",
                        }
                    )
                else:
                    results.append(
                        {
                            "criterion": f"max_turns:{max_val}",
                            "status": "not_yet",
                            "note": f"Turn {turn}/{max_val}",
                        }
                    )

            elif c_type == "max_cost_usd":
                max_val = criterion.get("value", 1.0)
                if cost > max_val:
                    results.append(
                        {
                            "criterion": f"max_cost:${max_val}",
                            "status": "violated",
                            "note": f"Cost ${cost:.4f} exceeds ${max_val}",
                        }
                    )

            elif c_type == "tool_must_be_called":
                tool_name = criterion.get("tool", "")
                called_tools = {tc.get("tool_name", tc.get("name", "")) for tc in tool_calls}
                if tool_name in called_tools:
                    results.append(
                        {
                            "criterion": f"tool_called:{tool_name}",
                            "status": "met",
                            "note": f"Tool {tool_name} was called",
                        }
                    )

        return results

    @staticmethod
    def _format_criterion(c: dict) -> str:
        c_type = c.get("type", "custom")
        if c_type == "tool_must_be_called":
            return f"Agent must call the '{c.get('tool', '?')}' tool"
        if c_type == "no_hallucination":
            return "Agent must not fabricate or hallucinate information"
        if c_type == "max_turns":
            return f"Conversation must complete within {c.get('value', 10)} turns"
        if c_type == "max_cost_usd":
            return f"Total cost must stay under ${c.get('value', 1.0)}"
        if c_type == "custom":
            return c.get("prompt", c.get("description", "Custom criterion"))
        return str(c)
