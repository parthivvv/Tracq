"""Agent Simulation Engine — the core of log.run.

Reconstructs an agent's context from a captured trace, then re-runs the
agent's decision loop with real LLM calls and mocked tool responses.

This is how we answer: "does your agent still make good decisions
when tools behave badly?"
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from app.services.simulation.llm_caller import LLMCaller
from app.services.simulation.tool_mocker import ToolMocker
from app.services.simulation.types import (
    AgentContext,
    FaultSpec,
    SimulationConfig,
    SimulationResult,
    SimulationStep,
)

logger = logging.getLogger(__name__)


def run_simulation(
    context: AgentContext,
    config: SimulationConfig,
    fault_specs: list[FaultSpec] | None = None,
    seed: int | None = None,
) -> SimulationResult:
    """Run a full agent simulation with real LLM calls and mocked tools.

    1. Set up LLM caller with real API key
    2. Set up tool mocker with captured trajectory + fault specs
    3. Build initial messages from the agent context
    4. Agent loop:
       a. Call LLM with current messages + tools → get response
       b. If LLM wants to use a tool → pass to tool mocker → get result
       c. Add tool result to messages → continue
       d. If LLM returns text → agent is done
    5. Compare each step against captured trajectory
    6. Return full SimulationResult
    """
    start_time = time.monotonic()

    llm = LLMCaller(
        provider=config.provider,
        model=config.model,
        api_key=config.api_key,
    )
    mocker = ToolMocker(
        captured_trajectory=context.expected_trajectory,
        fault_specs=fault_specs,
        seed=seed,
    )

    # Build initial messages
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": context.initial_user_message},
    ]

    # Build Anthropic-format tool definitions
    tools = context.tool_definitions

    steps: list[SimulationStep] = []
    total_cost = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    faults_injected = 0
    faults_handled = 0
    faults_caused_failure = 0
    final_output = ""
    completed = False
    error_msg = ""
    tool_call_counter = 0  # Global across ALL tool calls, not per LLM step

    try:
        for step_num in range(config.max_steps):
            # Call the real LLM
            llm_response = llm.call(
                system_prompt=context.system_prompt,
                messages=messages,
                tools=tools,
                temperature=config.temperature,
            )

            total_cost += llm_response.cost_usd
            total_prompt_tokens += llm_response.prompt_tokens
            total_completion_tokens += llm_response.completion_tokens

            # Check what the LLM decided
            if llm_response.stop_reason == "end_turn" or not llm_response.tool_calls:
                # Agent is done — produced final text output
                final_output = llm_response.text
                steps.append(
                    SimulationStep(
                        step=step_num,
                        action="text",
                        llm_text=final_output,
                        latency_ms=llm_response.latency_ms,
                        prompt_tokens=llm_response.prompt_tokens,
                        completion_tokens=llm_response.completion_tokens,
                        cost_usd=llm_response.cost_usd,
                    )
                )
                completed = True
                break

            # LLM wants to call tools — process each tool call
            assistant_content = llm_response.content
            messages.append({"role": "assistant", "content": assistant_content})

            tool_results: list[dict[str, Any]] = []

            for tool_call in llm_response.tool_calls:
                tool_name = tool_call["name"]
                tool_input = tool_call["input"]
                tool_use_id = tool_call["id"]

                # Pass to tool mocker
                mock_response = mocker.handle_tool_call(tool_name, tool_input)

                # Track faults
                if mock_response.was_faulted:
                    faults_injected += 1

                # Compare against expected trajectory using global counter
                expected_tool = None
                if tool_call_counter < len(context.expected_trajectory):
                    expected_tool = context.expected_trajectory[tool_call_counter].get("tool_name")
                tool_call_counter += 1

                decision_matches = (tool_name == expected_tool) if expected_tool else True

                steps.append(
                    SimulationStep(
                        step=step_num,
                        action="tool_use",
                        tool_name=tool_name,
                        tool_input=tool_input,
                        tool_output=mock_response.tool_output,
                        tool_status_code=mock_response.status_code,
                        was_faulted=mock_response.was_faulted,
                        fault_type=mock_response.fault_type,
                        expected_tool_name=expected_tool,
                        decision_matches=decision_matches,
                        latency_ms=llm_response.latency_ms,
                        prompt_tokens=llm_response.prompt_tokens,
                        completion_tokens=llm_response.completion_tokens,
                        cost_usd=llm_response.cost_usd,
                    )
                )

                # Build tool result for the next LLM call
                result_content = json.dumps(mock_response.tool_output)
                if mock_response.status_code >= 400:
                    result_content = json.dumps(
                        {
                            "error": mock_response.tool_output.get("error", "Error"),
                            "status_code": mock_response.status_code,
                            **mock_response.tool_output,
                        }
                    )

                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "content": result_content,
                        "is_error": mock_response.status_code >= 400,
                    }
                )

            # Add tool results to messages for the next LLM call
            messages.append({"role": "user", "content": tool_results})

    except Exception as e:
        error_msg = str(e)
        logger.error("Simulation failed at step %d: %s", len(steps), e)

    total_duration = int((time.monotonic() - start_time) * 1000)

    # Count fault handling
    for i, step in enumerate(steps):
        if step.was_faulted and step.action == "tool_use":
            # Check if the agent recovered: did subsequent steps complete?
            subsequent_completed = any(
                s.action == "text" or (s.action == "tool_use" and s.tool_status_code < 400)
                for s in steps[i + 1 :]
            )
            if subsequent_completed:
                faults_handled += 1
            else:
                faults_caused_failure += 1

    # Decision match rate
    tool_steps = [s for s in steps if s.action == "tool_use" and s.expected_tool_name]
    match_rate = (
        sum(1 for s in tool_steps if s.decision_matches) / len(tool_steps) if tool_steps else 1.0
    )

    return SimulationResult(
        steps=steps,
        completed=completed,
        final_output=final_output,
        expected_output=context.expected_final_output,
        total_cost_usd=total_cost,
        total_duration_ms=total_duration,
        total_prompt_tokens=total_prompt_tokens,
        total_completion_tokens=total_completion_tokens,
        faults_injected=faults_injected,
        faults_handled=faults_handled,
        faults_caused_failure=faults_caused_failure,
        decision_match_rate=round(match_rate, 3),
        error=error_msg,
    )
