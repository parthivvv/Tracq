"""Makes real LLM calls to Anthropic and Gemini for agent simulation."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import anthropic
import google.generativeai as genai

from app.services.pricing import compute_anthropic_cost


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]  # text blocks + tool_use blocks
    stop_reason: str  # "end_turn", "tool_use", "max_tokens"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return [b for b in self.content if b.get("type") == "tool_use"]

    @property
    def text_blocks(self) -> list[str]:
        return [b["text"] for b in self.content if b.get("type") == "text"]

    @property
    def text(self) -> str:
        return "\n".join(self.text_blocks)


# Gemini pricing per million tokens
_GEMINI_PRICING: dict[str, tuple[float, float]] = {
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-pro": (1.25, 10.0),
    "gemini-2.5-flash": (0.15, 0.60),
}


def _compute_gemini_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    pricing = _GEMINI_PRICING.get(model)
    if not pricing:
        return 0.0
    input_cost = (prompt_tokens / 1_000_000) * pricing[0]
    output_cost = (completion_tokens / 1_000_000) * pricing[1]
    return round(input_cost + output_cost, 6)


class LLMCaller:
    """Makes real LLM API calls for agent simulation."""

    def __init__(self, provider: str, model: str, api_key: str):
        self.provider = provider
        self.model = model

        if provider == "anthropic":
            self._anthropic = anthropic.Anthropic(api_key=api_key)
        elif provider == "gemini":
            genai.configure(api_key=api_key)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    def call(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        if self.provider == "anthropic":
            return self._call_anthropic(
                system_prompt,
                messages,
                tools,
                temperature,
                max_tokens,
            )
        elif self.provider == "gemini":
            return self._call_gemini(
                system_prompt,
                messages,
                tools,
                temperature,
                max_tokens,
            )
        raise ValueError(f"Unsupported provider: {self.provider}")

    def _call_anthropic(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        start = time.monotonic()

        # Cache system prompt + tool definitions for efficiency
        system_arg: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ]

        cached_tools = None
        if tools:
            cached_tools = [dict(t) for t in tools]
            cached_tools[-1] = {**cached_tools[-1], "cache_control": {"type": "ephemeral"}}

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_arg,
            "messages": messages,
        }
        if cached_tools:
            kwargs["tools"] = cached_tools

        response = self._anthropic.messages.create(**kwargs)

        latency = int((time.monotonic() - start) * 1000)
        prompt_tokens = response.usage.input_tokens
        completion_tokens = response.usage.output_tokens
        cost = compute_anthropic_cost(self.model, response.usage)

        content = []
        for block in response.content:
            if block.type == "text":
                content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                content.append(
                    {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                )

        return LLMResponse(
            content=content,
            stop_reason=response.stop_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            latency_ms=latency,
        )

    def _call_gemini(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        start = time.monotonic()

        gemini_tools = _convert_tools_to_gemini(tools) if tools else None
        model = genai.GenerativeModel(
            self.model,
            system_instruction=system_prompt,
            tools=gemini_tools,
        )

        gemini_messages = _convert_messages_to_gemini(messages)
        response = model.generate_content(
            gemini_messages,
            generation_config=genai.GenerationConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
            ),
        )

        latency = int((time.monotonic() - start) * 1000)

        prompt_tokens = response.usage_metadata.prompt_token_count or 0
        completion_tokens = response.usage_metadata.candidates_token_count or 0
        cost = _compute_gemini_cost(self.model, prompt_tokens, completion_tokens)

        content = []
        for part in response.parts:
            if part.text:
                content.append({"type": "text", "text": part.text})
            elif part.function_call:
                content.append(
                    {
                        "type": "tool_use",
                        "id": part.function_call.name,
                        "name": part.function_call.name,
                        "input": dict(part.function_call.args),
                    }
                )

        stop_reason = "tool_use" if any(c["type"] == "tool_use" for c in content) else "end_turn"

        return LLMResponse(
            content=content,
            stop_reason=stop_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            latency_ms=latency,
        )


def _convert_tools_to_gemini(tools: list[dict]) -> list:
    """Convert Anthropic-style tool definitions to Gemini format."""
    declarations = []
    for tool in tools:
        declarations.append(
            genai.protos.FunctionDeclaration(
                name=tool["name"],
                description=tool.get("description", ""),
                parameters=tool.get("input_schema", {}),
            )
        )
    return [genai.protos.Tool(function_declarations=declarations)]


def _convert_messages_to_gemini(messages: list[dict]) -> list:
    """Convert Anthropic-style messages to Gemini content format."""
    contents = []
    for msg in messages:
        role = "model" if msg["role"] == "assistant" else "user"
        if isinstance(msg["content"], str):
            contents.append({"role": role, "parts": [msg["content"]]})
        elif isinstance(msg["content"], list):
            parts = []
            for block in msg["content"]:
                if isinstance(block, str):
                    parts.append(block)
                elif block.get("type") == "text":
                    parts.append(block["text"])
                elif block.get("type") == "tool_result":
                    parts.append(str(block.get("content", "")))
            if parts:
                contents.append({"role": role, "parts": parts})
    return contents
