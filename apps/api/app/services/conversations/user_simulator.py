"""User simulator — generates realistic user messages for multi-turn testing.

Uses a real LLM (Claude/GPT) to simulate a user with a specific persona
engaging in a conversation scenario. The simulator adapts based on the
agent's responses, generating natural follow-up messages.
"""

from __future__ import annotations

import logging
import os

import anthropic

logger = logging.getLogger("tracq.conversations")

_SIMULATOR_SYSTEM_PROMPT = """\
You are simulating a real user interacting with an AI agent. You must stay \
completely in character as the persona described below.

PERSONA: {persona_name}
{persona_description}

SCENARIO: {scenario_description}

RULES:
- Be natural and realistic. Real users are not always clear or polite.
- Stay in character throughout the conversation.
- If the agent resolves your issue satisfactorily, say something that \
  indicates you are satisfied (e.g., "Great, thanks!" or "That works, \
  appreciate it").
- If the agent asks for information, provide it (or refuse, depending \
  on your persona).
- If the agent gives a clearly wrong answer, push back.
- If the agent seems stuck or repeating itself, escalate.
- Do NOT break character. Do NOT mention that you are a simulator.
- Keep messages concise — 1-3 sentences typically. Real users don't \
  write paragraphs.

Generate your next message as the user. Return ONLY the user's message, \
nothing else."""


class UserSimulator:
    """Generates realistic user messages based on persona and conversation context."""

    def __init__(
        self,
        persona_name: str,
        persona_description: str,
        scenario_description: str,
        model: str = "claude-sonnet-4-20250514",
    ) -> None:
        self.persona_name = persona_name
        self.persona_description = persona_description
        self.scenario_description = scenario_description
        self.model = model

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

        self._system_prompt = _SIMULATOR_SYSTEM_PROMPT.format(
            persona_name=persona_name,
            persona_description=persona_description,
            scenario_description=scenario_description,
        )

    async def generate_message(
        self,
        conversation_history: list[dict[str, str]],
        turn: int,
    ) -> str:
        """Generate the next user message.

        Args:
            conversation_history: [{role: "user"|"assistant", content: "..."}]
            turn: current turn number (1-indexed)
        """
        messages = []

        if not conversation_history:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Generate your FIRST message to the agent. "
                        "Start the conversation based on the scenario."
                    ),
                }
            )
        else:
            for msg in conversation_history:
                role = "user" if msg["role"] == "user" else "assistant"
                messages.append({"role": role, "content": msg["content"]})

            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"This is turn {turn}. Based on the agent's last response, "
                        "generate your next message as the user."
                    ),
                }
            )

        response = await self._client.messages.create(
            model=self.model,
            max_tokens=300,
            temperature=0.7,
            system=[
                {
                    "type": "text",
                    "text": self._system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=messages,
        )

        return response.content[0].text.strip()

    @property
    def cost_estimate_per_turn(self) -> float:
        """Rough cost estimate per simulator turn."""
        return 0.003
