# tracq

Python SDK for [Tracq](https://tracq.dev) — the QA platform for AI agents.

## Install

```bash
pip install tracq
```

For auto-instrumentation of specific frameworks:

```bash
pip install "tracq[openai]"       # OpenAI
pip install "tracq[anthropic]"    # Anthropic
pip install "tracq[langchain]"    # LangChain / LangGraph
pip install "tracq[all]"          # All supported frameworks
```

## Quick Start — Zero-Code Auto-Instrumentation

```python
import tracq
tracq.init()

# That's it. Traces from OpenAI, Anthropic, LangChain, CrewAI,
# LlamaIndex, and more flow automatically to your Tracq dashboard.
```

Set your API key and base URL via environment variables:

```bash
export TRACQ_API_KEY=tr_your_key_here
export TRACQ_BASE_URL=https://your-tracq-instance.com
```

## Manual Instrumentation — Async Decorator

```python
from tracq import AsyncLogRun

lr = AsyncLogRun(api_key="tr_your_key_here")

@lr.trace("my-agent", system_prompt=PROMPT, tool_schemas=TOOLS)
async def handle_request(user_input: str) -> str:
    result = await search_kb(user_input)
    lr.tool_call("search_kb", input={"q": user_input}, output=result)
    lr.llm_call("claude-sonnet-4-20250514", provider="anthropic",
                prompt_tokens=500, completion_tokens=100, cost_usd=0.01)
    return "Response to user"
```

## Sync Client

```python
from tracq import LogRun

lr = LogRun(api_key="tr_your_key_here")

@lr.trace("my-agent")
def handle_request(user_input):
    lr.tool_call("search", input={"q": user_input}, output={"results": 5})
    lr.llm_call("gpt-4o", provider="openai", prompt_tokens=500, completion_tokens=100)
    return "Response"
```

## Custom Events and Constraints

```python
# Record business logic events
lr.event("payment_validated", {"amount": 99.99, "currency": "USD"})

# Declare constraints for test generation
lr.constraint("max_refund_amount", 500.0, "Maximum refund without manager approval")
```

## Context Manager

```python
with lr.start_trace("my-agent", name="custom-trace") as trace:
    trace.full_input = "User's question"
    lr.tool_call("search", input={"q": "test"})
    lr.llm_call("gpt-4o", prompt_tokens=200)
    trace.full_output = "Agent's response"
```
