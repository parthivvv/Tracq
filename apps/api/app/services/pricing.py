"""Shared pricing module for all Anthropic API calls.

Centralizes cost computation so agents, simulation engine, and conversation
services all use the same pricing data. Handles prompt caching tokens
(cache_read at 90% discount, cache_creation at 25% premium).
"""

from __future__ import annotations

from typing import Any

# Anthropic pricing per million tokens: (input, output, cache_read, cache_creation)
_ANTHROPIC_PRICING: dict[str, tuple[float, float, float, float]] = {
    "claude-sonnet-4-20250514": (3.0, 15.0, 0.30, 3.75),
    "claude-sonnet-4-6-20250627": (3.0, 15.0, 0.30, 3.75),
    "claude-haiku-4-5-20251001": (0.80, 4.0, 0.08, 1.0),
    "claude-opus-4-20250514": (15.0, 75.0, 1.50, 18.75),
    "claude-opus-4-6-20250627": (15.0, 75.0, 1.50, 18.75),
}


def compute_anthropic_cost(model: str, usage: Any) -> float:
    """Compute cost from an Anthropic API usage object.

    Handles both cached and non-cached responses. The usage object
    from anthropic.messages.create() has:
    - input_tokens: non-cached input tokens
    - output_tokens: output tokens
    - cache_read_input_tokens: tokens served from cache (90% cheaper)
    - cache_creation_input_tokens: tokens written to cache (25% more expensive)
    """
    pricing = _ANTHROPIC_PRICING.get(model)
    if not pricing:
        # Fallback: try prefix match for future model versions
        for known_model, p in _ANTHROPIC_PRICING.items():
            if model.startswith(known_model.rsplit("-", 1)[0]):
                pricing = p
                break
        if not pricing:
            return 0.0

    input_rate, output_rate, cache_read_rate, cache_create_rate = pricing

    input_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    cache_read_tokens = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_create_tokens = getattr(usage, "cache_creation_input_tokens", 0) or 0

    # When caching is active, input_tokens is the non-cached portion.
    # cache_read_input_tokens are the tokens served from cache.
    # cache_creation_input_tokens are tokens written to cache for the first time.
    cost = (
        (input_tokens * input_rate)
        + (output_tokens * output_rate)
        + (cache_read_tokens * cache_read_rate)
        + (cache_create_tokens * cache_create_rate)
    ) / 1_000_000

    return round(cost, 6)
