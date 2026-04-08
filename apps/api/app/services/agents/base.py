"""Base agent framework for Tracq autonomous agents.

Uses Anthropic's native tool_use API for reliable, observable,
production-grade agentic loops. Each agent has a set of tools,
a system prompt, cost/iteration limits, and produces structured results.

Every tool call is logged. Every decision is traceable.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine

import anthropic

from app.services.pricing import compute_anthropic_cost

logger = logging.getLogger("tracq.agents")


@dataclass
class ToolDefinition:
    """A tool the agent can call."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[..., Coroutine[Any, Any, Any]]

    def to_anthropic(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class ToolCallLog:
    """Record of a single tool call made by the agent."""

    tool_name: str
    tool_input: dict[str, Any]
    tool_output: Any
    duration_ms: int = 0
    error: str = ""


@dataclass
class AgentResult:
    """The output of an agent run."""

    output: str
    structured_output: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[ToolCallLog] = field(default_factory=list)
    iterations: int = 0
    total_cost_usd: float = 0.0
    total_duration_ms: int = 0
    stopped_reason: str = ""  # "complete", "max_iterations", "max_cost", "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": self.output,
            "structured_output": self.structured_output,
            "tool_calls": [
                {
                    "tool": tc.tool_name,
                    "input": tc.tool_input,
                    "output": tc.tool_output if isinstance(tc.tool_output, (str, dict, list)) else str(tc.tool_output),
                    "duration_ms": tc.duration_ms,
                    "error": tc.error,
                }
                for tc in self.tool_calls
            ],
            "iterations": self.iterations,
            "total_cost_usd": round(self.total_cost_usd, 4),
            "total_duration_ms": self.total_duration_ms,
            "stopped_reason": self.stopped_reason,
        }


class TracqAgent:
    """Base class for Tracq autonomous agents.

    Uses Anthropic tool_use API. Each subclass defines:
    - system_prompt: what the agent does
    - tools: what it can call
    - max_iterations / max_cost_usd: safety limits

    Usage:
        agent = MyAgent()
        result = await agent.run("Analyze this failure", {"trace_id": "abc"})
    """

    name: str = "base_agent"
    system_prompt: str = "You are a helpful assistant."
    model: str = "claude-sonnet-4-20250514"
    max_iterations: int = 15
    max_cost_usd: float = 0.50
    allowed_tools: set[str] | None = None
    disallowed_tools: set[str] | None = None
    compact_threshold_tokens: int = 80_000

    def __init__(self) -> None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._tools: list[ToolDefinition] = []
        self._tool_handlers: dict[str, Callable] = {}
        self._setup_tools()

    def _setup_tools(self) -> None:
        """Override in subclass to register tools."""

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        handler: Callable,
    ) -> None:
        """Register a tool the agent can call."""
        tool = ToolDefinition(
            name=name,
            description=description,
            input_schema=input_schema,
            handler=handler,
        )
        self._tools.append(tool)
        self._tool_handlers[name] = handler

    @staticmethod
    def _estimate_tokens(messages: list[dict[str, Any]]) -> int:
        """Estimate token count from messages. ~4 chars per token for English."""
        return len(json.dumps(messages, default=str)) // 4

    async def _compact_messages(
        self,
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Summarize early iterations, preserve recent context.

        Keeps the original task (messages[0]) and the last 4 messages
        (2 recent exchange pairs). Summarizes everything in between.
        """
        if len(messages) < 8:
            return messages

        original_task = messages[0]
        recent = messages[-4:]
        to_summarize = messages[1:-4]

        summary_text = json.dumps(to_summarize, default=str)[:20000]

        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=1024,
                temperature=0,
                system=[
                    {
                        "type": "text",
                        "text": (
                            "Summarize this agent's progress concisely. Preserve: "
                            "key findings, important tool results, current hypotheses, "
                            "decisions made, and what remains to be done. "
                            "Be specific — include data points, not vague descriptions."
                        ),
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": f"Summarize the agent's work so far:\n\n{summary_text}",
                    }
                ],
            )
            summary = response.content[0].text
        except Exception:
            logger.warning("%s: compaction failed, keeping full context", self.name)
            return messages

        compacted = [
            original_task,
            {
                "role": "assistant",
                "content": f"[Context compacted — summary of previous iterations]\n\n{summary}",
            },
            {
                "role": "user",
                "content": "Continue from where you left off. Use the summary above as context.",
            },
            *recent,
        ]

        logger.info(
            "%s: compacted %d messages → %d (est. %d → %d tokens)",
            self.name,
            len(messages),
            len(compacted),
            self._estimate_tokens(messages),
            self._estimate_tokens(compacted),
        )
        return compacted

    def _build_tool_defs(self) -> list[dict[str, Any]]:
        """Build Anthropic tool definitions with filtering and cache_control."""
        tool_defs = [t.to_anthropic() for t in self._tools]

        # Apply tool restrictions — filter BEFORE sending to the API
        if self.allowed_tools is not None:
            tool_defs = [t for t in tool_defs if t["name"] in self.allowed_tools]
        if self.disallowed_tools:
            tool_defs = [t for t in tool_defs if t["name"] not in self.disallowed_tools]

        # Mark last tool for prompt caching
        if tool_defs:
            tool_defs[-1] = {**tool_defs[-1], "cache_control": {"type": "ephemeral"}}

        return tool_defs

    async def run(
        self,
        task: str,
        context: dict[str, Any] | None = None,
    ) -> AgentResult:
        """Execute the agent loop.

        Calls Claude with tools. For each tool_use response,
        executes the tool and feeds the result back. Continues
        until Claude produces a final text response or limits are hit.
        """
        start_time = time.monotonic()
        context = context or {}

        # Build the initial message
        context_text = ""
        if context:
            context_text = "\n\nContext:\n" + json.dumps(
                context, indent=2, default=str,
            )

        messages: list[dict[str, Any]] = [
            {"role": "user", "content": task + context_text},
        ]

        tool_defs = self._build_tool_defs()
        tool_calls_log: list[ToolCallLog] = []
        total_cost = 0.0
        iterations = 0
        stopped_reason = "complete"

        try:
            while iterations < self.max_iterations:
                if total_cost >= self.max_cost_usd:
                    stopped_reason = "max_cost"
                    logger.warning(
                        "%s: cost limit reached ($%.4f)",
                        self.name, total_cost,
                    )
                    break

                # Compact context if it's grown too large
                estimated_tokens = self._estimate_tokens(messages)
                if (
                    estimated_tokens > self.compact_threshold_tokens
                    and len(messages) >= 8
                ):
                    logger.info(
                        "%s: context at ~%d tokens, compacting",
                        self.name,
                        estimated_tokens,
                    )
                    messages = await self._compact_messages(messages)

                # Call Claude (system prompt + tools cached for efficiency)
                system_arg: Any = anthropic.NOT_GIVEN
                if self.system_prompt:
                    system_arg = [
                        {
                            "type": "text",
                            "text": self.system_prompt,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ]

                response = await self._client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    temperature=0,
                    system=system_arg,
                    messages=messages,
                    tools=tool_defs if tool_defs else anthropic.NOT_GIVEN,
                )

                # Track cost
                cost = self._compute_cost(response.usage)
                total_cost += cost
                iterations += 1

                logger.info(
                    "%s: iteration %d, stop=%s, cost=$%.4f",
                    self.name, iterations, response.stop_reason, cost,
                )

                # Check if agent is done (produced text output)
                if response.stop_reason == "end_turn":
                    text_blocks = [
                        b.text for b in response.content
                        if b.type == "text"
                    ]
                    output = "\n".join(text_blocks)

                    # Try to parse structured output from the text
                    structured = self._try_parse_json(output)

                    total_ms = int(
                        (time.monotonic() - start_time) * 1000,
                    )
                    return AgentResult(
                        output=output,
                        structured_output=structured,
                        tool_calls=tool_calls_log,
                        iterations=iterations,
                        total_cost_usd=total_cost,
                        total_duration_ms=total_ms,
                        stopped_reason="complete",
                    )

                # Process tool calls
                tool_use_blocks = [
                    b for b in response.content if b.type == "tool_use"
                ]

                if not tool_use_blocks:
                    # No tools and no end_turn — unusual
                    text_blocks = [
                        b.text for b in response.content
                        if b.type == "text"
                    ]
                    total_ms = int(
                        (time.monotonic() - start_time) * 1000,
                    )
                    return AgentResult(
                        output="\n".join(text_blocks),
                        tool_calls=tool_calls_log,
                        iterations=iterations,
                        total_cost_usd=total_cost,
                        total_duration_ms=total_ms,
                        stopped_reason="complete",
                    )

                # Add assistant message with tool_use blocks
                messages.append({
                    "role": "assistant",
                    "content": [
                        {
                            "type": b.type,
                            **({"text": b.text} if b.type == "text" else {}),
                            **(
                                {
                                    "id": b.id,
                                    "name": b.name,
                                    "input": b.input,
                                }
                                if b.type == "tool_use"
                                else {}
                            ),
                        }
                        for b in response.content
                    ],
                })

                # Execute each tool call
                tool_results = []
                for block in tool_use_blocks:
                    tc_start = time.monotonic()
                    tool_name = block.name
                    tool_input = block.input

                    # Enforce tool restrictions at runtime (defense in depth)
                    if self.disallowed_tools and tool_name in self.disallowed_tools:
                        tool_output = f"Error: tool '{tool_name}' is restricted for this agent"
                        error = tool_output
                        handler = None
                    elif self.allowed_tools is not None and tool_name not in self.allowed_tools:
                        tool_output = f"Error: tool '{tool_name}' is not in the allowed set"
                        error = tool_output
                        handler = None
                    else:
                        handler = self._tool_handlers.get(tool_name)

                    if handler is None and not error:
                        tool_output = f"Error: unknown tool '{tool_name}'"
                        error = tool_output
                    elif handler:
                        try:
                            tool_output = await handler(**tool_input)
                            error = ""
                        except Exception as e:
                            tool_output = f"Error: {e}"
                            error = str(e)

                    tc_duration = int(
                        (time.monotonic() - tc_start) * 1000,
                    )

                    tool_calls_log.append(ToolCallLog(
                        tool_name=tool_name,
                        tool_input=tool_input,
                        tool_output=tool_output,
                        duration_ms=tc_duration,
                        error=error,
                    ))

                    # Serialize output for Claude
                    if isinstance(tool_output, (dict, list)):
                        output_str = json.dumps(
                            tool_output, default=str,
                        )
                    else:
                        output_str = str(tool_output)

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": output_str[:10000],
                    })

                messages.append({"role": "user", "content": tool_results})

            if stopped_reason != "max_cost":
                stopped_reason = "max_iterations"

        except Exception as e:
            stopped_reason = "error"
            logger.exception("%s: agent loop error", self.name)
            total_ms = int((time.monotonic() - start_time) * 1000)
            return AgentResult(
                output=f"Agent error: {e}",
                tool_calls=tool_calls_log,
                iterations=iterations,
                total_cost_usd=total_cost,
                total_duration_ms=total_ms,
                stopped_reason="error",
            )

        total_ms = int((time.monotonic() - start_time) * 1000)
        return AgentResult(
            output="Agent stopped (limit reached)",
            tool_calls=tool_calls_log,
            iterations=iterations,
            total_cost_usd=total_cost,
            total_duration_ms=total_ms,
            stopped_reason=stopped_reason,
        )

    def _compute_cost(self, usage: Any) -> float:
        return compute_anthropic_cost(self.model, usage)

    @staticmethod
    def _try_parse_json(text: str) -> dict[str, Any]:
        """Try to extract JSON from the agent's text output."""
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, TypeError):
            pass
        return {}
