"""tracq — Python SDK for Tracq, the QA platform for AI agents.

Quick start (zero-code auto-instrumentation):
    import tracq
    tracq.init()

Manual instrumentation:
    from tracq import AsyncLogRun
    lr = AsyncLogRun(api_key="tr_xxx")

    @lr.trace("my-agent")
    async def handle(input):
        ...
"""

from tracq.async_client import AsyncLogRun
from tracq.auto_instrument import init
from tracq.client import LogRun
from tracq.types import LLMCallRecord, ToolCallRecord, TraceRecord

__all__ = [
    "AsyncLogRun",
    "LLMCallRecord",
    "LogRun",
    "ToolCallRecord",
    "TraceRecord",
    "init",
]

__version__ = "0.1.0"
