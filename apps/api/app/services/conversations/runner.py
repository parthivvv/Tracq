"""Conversation runner — orchestrates multi-turn agent testing.

Coordinates the User Simulator, Agent Adapter, and Judge in a loop:
  1. User Simulator generates a message
  2. Agent Adapter sends it to the actual agent
  3. Judge evaluates the agent's response
  4. Repeat until pass, fail, or max turns
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.services.conversations.agent_adapter import AgentResponse, HTTPAgentAdapter
from app.services.conversations.judge import ConversationJudge, JudgeVerdict
from app.services.conversations.user_simulator import UserSimulator

logger = logging.getLogger("tracq.conversations")


@dataclass
class TurnResult:
    turn: int
    user_message: str
    agent_response: str
    agent_tool_calls: list[dict[str, Any]] = field(default_factory=list)
    agent_latency_ms: int = 0
    agent_error: str = ""
    judge_verdict: str = "continue"
    judge_reasoning: str = ""
    criteria_status: list[dict[str, Any]] = field(default_factory=list)
    cost_usd: float = 0.0
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "user_message": self.user_message,
            "agent_response": self.agent_response,
            "agent_tool_calls": self.agent_tool_calls,
            "agent_latency_ms": self.agent_latency_ms,
            "agent_error": self.agent_error,
            "judge_verdict": self.judge_verdict,
            "judge_reasoning": self.judge_reasoning,
            "criteria_status": self.criteria_status,
            "cost_usd": self.cost_usd,
            "timestamp": self.timestamp,
        }


@dataclass
class ConversationResult:
    turns: list[TurnResult] = field(default_factory=list)
    final_verdict: str = ""
    final_reasoning: str = ""
    criteria_results: list[dict[str, Any]] = field(default_factory=list)
    total_turns: int = 0
    total_cost_usd: float = 0.0
    total_duration_ms: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "turns": [t.to_dict() for t in self.turns],
            "final_verdict": self.final_verdict,
            "final_reasoning": self.final_reasoning,
            "criteria_results": self.criteria_results,
            "total_turns": self.total_turns,
            "total_cost_usd": self.total_cost_usd,
            "total_duration_ms": self.total_duration_ms,
            "error": self.error,
        }


async def run_conversation(
    agent_endpoint: str,
    agent_headers: dict[str, str],
    scenario_description: str,
    persona_name: str,
    persona_description: str,
    criteria: list[dict[str, Any]],
    auto_criteria: list[dict[str, Any]] | None = None,
    max_turns: int = 10,
    simulator_model: str = "claude-sonnet-4-20250514",
) -> ConversationResult:
    """Run a full multi-turn conversation test.

    Creates a User Simulator (generates realistic messages),
    sends them to the actual agent (via HTTP),
    and judges each response against criteria.
    """
    start_time = time.monotonic()

    adapter = HTTPAgentAdapter(
        endpoint=agent_endpoint,
        headers=agent_headers,
    )
    simulator = UserSimulator(
        persona_name=persona_name,
        persona_description=persona_description,
        scenario_description=scenario_description,
        model=simulator_model,
    )
    judge = ConversationJudge(
        scenario_description=scenario_description,
        criteria=criteria,
        auto_criteria=auto_criteria,
        model=simulator_model,
    )

    conversation_history: list[dict[str, str]] = []
    turns: list[TurnResult] = []
    accumulated_cost = 0.0
    final_verdict = ""
    final_reasoning = ""
    error = ""

    try:
        for turn_num in range(1, max_turns + 1):
            # 1. User Simulator generates message
            user_message = await simulator.generate_message(
                conversation_history,
                turn_num,
            )
            accumulated_cost += simulator.cost_estimate_per_turn

            # 2. Send to actual agent
            agent_resp: AgentResponse = await adapter.send_message(
                message=user_message,
                session_id=f"tracq_test_{int(time.time())}",
                turn=turn_num,
                conversation_history=conversation_history,
            )

            # Update conversation history
            conversation_history.append(
                {
                    "role": "user",
                    "content": user_message,
                }
            )
            if agent_resp.message:
                conversation_history.append(
                    {
                        "role": "assistant",
                        "content": agent_resp.message,
                    }
                )

            # Handle agent errors
            if agent_resp.error:
                turn_result = TurnResult(
                    turn=turn_num,
                    user_message=user_message,
                    agent_response="",
                    agent_error=agent_resp.error,
                    agent_latency_ms=agent_resp.latency_ms,
                    judge_verdict="fail",
                    judge_reasoning=f"Agent error: {agent_resp.error}",
                    cost_usd=accumulated_cost,
                    timestamp=datetime.now(UTC).isoformat(),
                )
                turns.append(turn_result)
                final_verdict = "fail"
                final_reasoning = f"Agent errored on turn {turn_num}: {agent_resp.error}"
                break

            # 3. Judge evaluates
            verdict: JudgeVerdict = await judge.evaluate_turn(
                conversation_history=conversation_history,
                turn=turn_num,
                agent_tool_calls=agent_resp.tool_calls,
                accumulated_cost=accumulated_cost,
            )
            accumulated_cost += verdict.cost_usd

            turn_result = TurnResult(
                turn=turn_num,
                user_message=user_message,
                agent_response=agent_resp.message,
                agent_tool_calls=agent_resp.tool_calls,
                agent_latency_ms=agent_resp.latency_ms,
                judge_verdict=verdict.verdict,
                judge_reasoning=verdict.reasoning,
                criteria_status=verdict.criteria_status,
                cost_usd=accumulated_cost,
                timestamp=datetime.now(UTC).isoformat(),
            )
            turns.append(turn_result)

            logger.info(
                "Turn %d: verdict=%s reasoning=%s",
                turn_num,
                verdict.verdict,
                verdict.reasoning[:100],
            )

            # Check verdict
            if verdict.verdict == "pass":
                final_verdict = "pass"
                final_reasoning = verdict.reasoning
                break
            elif verdict.verdict == "fail":
                final_verdict = "fail"
                final_reasoning = verdict.reasoning
                break

        # If we exhausted max turns without a verdict
        if not final_verdict:
            final_verdict = "fail"
            final_reasoning = f"Conversation did not complete within {max_turns} turns"

    except Exception as e:
        error = str(e)[:500]
        final_verdict = "error"
        final_reasoning = f"Conversation runner error: {error}"
        logger.exception("Conversation test failed")

    finally:
        await adapter.close()

    total_duration = int((time.monotonic() - start_time) * 1000)

    # Compile final criteria results from the last turn
    criteria_results = turns[-1].criteria_status if turns else []

    return ConversationResult(
        turns=turns,
        final_verdict=final_verdict,
        final_reasoning=final_reasoning,
        criteria_results=criteria_results,
        total_turns=len(turns),
        total_cost_usd=accumulated_cost,
        total_duration_ms=total_duration,
        error=error,
    )
