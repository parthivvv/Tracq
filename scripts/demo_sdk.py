#!/usr/bin/env python3
"""Demo: How a customer uses the Tracq SDK.

Prerequisites:
  1. API running at localhost:8000
  2. An API key (run `bash scripts/seed.sh` first, or create one via the API)

Usage:
  cd /path/to/Tract
  API_KEY=tr_xxx python scripts/demo_sdk.py
"""

from __future__ import annotations

import os
import sys
import time

# Add SDK to path for local development
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "packages", "sdk-python", "src"))

from tracq import LogRun

API_KEY = os.environ.get("API_KEY", "")
BASE_URL = os.environ.get("TRACQ_URL", "http://localhost:8000")

if not API_KEY:
    print("Set API_KEY environment variable first.")
    print("  Run: bash scripts/seed.sh")
    print("  Then create an API key via the dashboard or API.")
    sys.exit(1)


# Initialize the SDK — this is all a customer needs
lr = LogRun(api_key=API_KEY, base_url=BASE_URL)


# Example 1: Decorator-based tracing
@lr.trace("customer-support-agent")
def handle_support_ticket(user_message: str) -> str:
    # Simulate tool calls
    lr.tool_call(
        "search_knowledge_base",
        input={"query": user_message},
        output={"results": 3, "top_result": "How to reset your password"},
    )

    lr.tool_call(
        "get_customer_info",
        input={"query": user_message},
        output={"name": "Jane Doe", "plan": "pro", "tickets": 5},
    )

    # Simulate LLM call
    lr.llm_call(
        "gpt-4o",
        provider="openai",
        prompt_tokens=450,
        completion_tokens=120,
        cost_usd=0.012,
    )

    return "I've found the solution! Here's how to reset your password..."


# Example 2: Context manager tracing
def run_research_query(topic: str) -> str:
    with lr.start_trace("research-agent", name="research-query") as trace:
        trace.input_preview = f"Research: {topic}"
        trace.metadata = {"topic": topic, "source": "demo"}

        lr.tool_call(
            "web_search",
            input={"query": topic},
            output={"results": 15},
        )

        lr.tool_call(
            "summarize_results",
            input={"count": 15},
            output={"summary_length": 500},
            cost_usd=0.005,
        )

        lr.llm_call(
            "claude-sonnet-4-20250514",
            provider="anthropic",
            prompt_tokens=2000,
            completion_tokens=800,
            cost_usd=0.024,
        )

        result = f"Based on 15 sources, here's the analysis of {topic}..."
        trace.output_preview = result
        return result


if __name__ == "__main__":
    print("=== Tracq SDK Demo ===\n")

    print("1. Sending support ticket trace...")
    result1 = handle_support_ticket("I forgot my password, can you help?")
    print(f"   Result: {result1[:60]}...")
    print("   Trace sent\n")

    print("2. Sending research query trace...")
    result2 = run_research_query("AI agent deployment best practices 2026")
    print(f"   Result: {result2[:60]}...")
    print("   Trace sent\n")

    print("3. Sending a failing trace...")

    @lr.trace("customer-support-agent")
    def handle_failing_ticket(msg: str) -> str:
        lr.tool_call(
            "payment_api",
            input={"action": "refund"},
            output={"error": "Rate limited"},
            status_code=429,
            error="Too Many Requests",
        )
        raise RuntimeError("Payment API is down")

    try:
        handle_failing_ticket("I need a refund")
    except RuntimeError:
        print("   Error trace sent (expected failure)\n")

    lr.close()

    print("=== Done! ===")
    print(f"Open {BASE_URL.replace('8000', '3000')}/dashboard/traces to see your traces.")
