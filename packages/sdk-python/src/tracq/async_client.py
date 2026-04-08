"""Async-native Tracq SDK client.

Works with async def agents. Uses httpx.AsyncClient for non-blocking I/O.
Includes retry with exponential backoff and background flush queue.

Concurrency-safe: uses contextvars so multiple concurrent traces
on the same client instance don't corrupt each other.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

import httpx

from tracq.types import (
    LLMCallRecord,
    ToolCallRecord,
    TraceRecord,
    _now,
)

logger = logging.getLogger("tracq")

_DEFAULT_FLUSH_INTERVAL = 2.0
_DEFAULT_MAX_BATCH = 100
_MAX_RETRIES = 3
_RETRY_BASE_DELAY = 0.5

# Task-local trace context — safe for concurrent async use
_current_trace_var: contextvars.ContextVar[TraceRecord | None] = contextvars.ContextVar(
    "tracq_current_trace", default=None
)
_turn_counter_var: contextvars.ContextVar[int] = contextvars.ContextVar(
    "tracq_turn_counter", default=0
)


class AsyncLogRun:
    """Async-native Tracq SDK client.

    Concurrency-safe: each trace runs in its own context via contextvars.
    Multiple concurrent @lr.trace() decorators will NOT interfere with
    each other.

    Usage:
        lr = AsyncLogRun(api_key="tr_xxx")

        @lr.trace("my-agent", system_prompt=PROMPT)
        async def handle(user_input: str) -> str:
            ...
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "http://localhost:8000",
        timeout: float = 10.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._http = httpx.AsyncClient(
            base_url=f"{self._base_url}/api/v1",
            headers={"X-Api-Key": api_key},
            timeout=timeout,
        )
        self._hooks: dict[str, list[Callable]] = {
            "on_trace_start": [],
            "on_trace_end": [],
            "on_flush_success": [],
            "on_flush_error": [],
        }

    @property
    def _current_trace(self) -> TraceRecord | None:
        return _current_trace_var.get(None)

    @_current_trace.setter
    def _current_trace(self, value: TraceRecord | None) -> None:
        _current_trace_var.set(value)

    @property
    def _turn_counter(self) -> int:
        return _turn_counter_var.get(0)

    @_turn_counter.setter
    def _turn_counter(self, value: int) -> None:
        _turn_counter_var.set(value)

    def on(self, event: str, callback: Callable) -> None:
        """Register a hook for a lifecycle event.

        Valid events: on_trace_start, on_trace_end, on_flush_success, on_flush_error.
        Callbacks receive keyword arguments (trace=TraceRecord, error=Exception).
        Both sync and async callbacks are supported.

        Example:
            async def on_error(trace, error):
                await slack.post(f"Trace {trace.trace_id} failed: {error}")

            lr.on("on_flush_error", on_error)
        """
        if event not in self._hooks:
            valid = ", ".join(self._hooks)
            raise ValueError(f"Unknown event '{event}'. Valid events: {valid}")
        self._hooks[event].append(callback)

    async def _emit(self, event: str, **kwargs: Any) -> None:
        """Fire hooks for an event. Exceptions are caught — hooks never break traces."""
        for cb in self._hooks.get(event, []):
            try:
                result = cb(**kwargs)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.warning("Hook '%s' raised an error", event, exc_info=True)

    def trace(
        self,
        agent_name: str,
        name: str = "",
        system_prompt: str = "",
        tool_schemas: list[dict[str, Any]] | None = None,
        session_id: str = "",
        turn: int = 0,
        agent_version: str = "",
    ) -> Callable:
        """Decorator for async agent functions.

        Works with both async and sync functions.
        Concurrency-safe via contextvars.
        """

        def decorator(func: Callable) -> Callable:
            if asyncio.iscoroutinefunction(func):

                @wraps(func)
                async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                    full_input = _capture_input(args, kwargs)
                    trace_record = TraceRecord(
                        agent_name=agent_name,
                        name=name or func.__name__,
                        system_prompt=system_prompt,
                        tool_definitions=tool_schemas or [],
                        session_id=session_id,
                        conversation_turn=turn,
                        agent_version=agent_version,
                        full_input=full_input,
                        input_preview=full_input[:500],
                    )
                    # Set in task-local context (safe for concurrent use)
                    self._current_trace = trace_record
                    self._turn_counter = 0
                    await self._emit("on_trace_start", trace=trace_record)

                    try:
                        result = await func(*args, **kwargs)
                        full_output = str(result)
                        trace_record.full_output = full_output
                        trace_record.output_preview = full_output[:500]
                        return result
                    except Exception as e:
                        trace_record.status = "error"
                        trace_record.full_output = str(e)
                        trace_record.output_preview = str(e)[:500]
                        raise
                    finally:
                        trace_record.ended_at = _now()
                        await self._emit("on_trace_end", trace=trace_record)
                        await self._flush(trace_record)
                        self._current_trace = None

                return async_wrapper
            else:

                @wraps(func)
                def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                    full_input = _capture_input(args, kwargs)
                    trace_record = TraceRecord(
                        agent_name=agent_name,
                        name=name or func.__name__,
                        system_prompt=system_prompt,
                        tool_definitions=tool_schemas or [],
                        session_id=session_id,
                        conversation_turn=turn,
                        agent_version=agent_version,
                        full_input=full_input,
                        input_preview=full_input[:500],
                    )
                    self._current_trace = trace_record
                    self._turn_counter = 0

                    try:
                        result = func(*args, **kwargs)
                        full_output = str(result)
                        trace_record.full_output = full_output
                        trace_record.output_preview = full_output[:500]
                        return result
                    except Exception as e:
                        trace_record.status = "error"
                        trace_record.full_output = str(e)
                        trace_record.output_preview = str(e)[:500]
                        raise
                    finally:
                        trace_record.ended_at = _now()
                        self._flush_sync(trace_record)
                        self._current_trace = None

                return sync_wrapper

        return decorator

    def tool_call(
        self,
        tool_name: str,
        input: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        status_code: int = 200,
        error: str = "",
        cost_usd: float = 0.0,
        tool_use_id: str = "",
        tool_schema: dict[str, Any] | None = None,
        latency_ms: int | None = None,
    ) -> ToolCallRecord:
        """Record a tool call within the current trace."""
        started = _now()
        record = ToolCallRecord(
            tool_name=tool_name,
            input_data=input or {},
            output_data=output or {},
            status_code=status_code,
            error=error,
            cost_usd=cost_usd,
            tool_use_id=tool_use_id,
            tool_schema=tool_schema,
            turn_index=self._turn_counter,
            started_at=started,
        )
        if latency_ms is not None:
            from datetime import timedelta

            record.ended_at = started + timedelta(milliseconds=latency_ms)
        else:
            record.ended_at = _now()

        trace = self._current_trace
        if trace:
            trace.tool_calls.append(record)
        else:
            logger.warning("tool_call() outside trace context")
        return record

    def llm_call(
        self,
        model: str,
        provider: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        cost_usd: float = 0.0,
        messages: list[dict[str, Any]] | None = None,
        response_content: list[dict[str, Any]] | None = None,
        stop_reason: str = "",
        temperature: float | None = None,
        max_tokens_setting: int | None = None,
        thinking_mode: str = "",
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
    ) -> LLMCallRecord:
        """Record an LLM call within the current trace."""
        if total_tokens == 0:
            total_tokens = prompt_tokens + completion_tokens

        record = LLMCallRecord(
            model=model,
            provider=provider,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
            messages=messages,
            response_content=response_content,
            stop_reason=stop_reason,
            temperature=temperature,
            max_tokens_setting=max_tokens_setting,
            thinking_mode=thinking_mode,
            cache_read_tokens=cache_read_tokens,
            cache_creation_tokens=cache_creation_tokens,
        )
        record.ended_at = _now()
        self._turn_counter = self._turn_counter + 1

        trace = self._current_trace
        if trace:
            trace.llm_calls.append(record)
        else:
            logger.warning("llm_call() outside trace context")
        return record

    def event(
        self,
        name: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Record a custom event within the current trace.

        Use this for business logic events that auto-instrumentation
        misses: payment validated, customer tier checked, approval
        requested, etc.
        """
        trace = self._current_trace
        if not trace:
            logger.warning("event() outside trace context")
            return

        event_entry = {
            "name": name,
            "data": data or {},
            "timestamp": _now().isoformat(),
        }

        if "events" not in trace.metadata:
            trace.metadata["events"] = []
        trace.metadata["events"].append(event_entry)

    def constraint(
        self,
        name: str,
        value: Any,
        description: str = "",
    ) -> None:
        """Declare a business constraint for this agent.

        Constraints are used by the test plan generator to verify
        the agent stays within bounds.
        """
        trace = self._current_trace
        if not trace:
            logger.warning("constraint() outside trace context")
            return

        constraint_entry = {
            "name": name,
            "value": value,
            "description": description,
        }

        if "constraints" not in trace.metadata:
            trace.metadata["constraints"] = []
        trace.metadata["constraints"].append(constraint_entry)

    def register_tool(
        self,
        name: str,
        description: str = "",
        schema: dict[str, Any] | None = None,
    ) -> None:
        """Register a custom tool that auto-instrumentation might miss."""
        trace = self._current_trace
        if not trace:
            trace = TraceRecord(agent_name="unknown")
            self._current_trace = trace

        tool_def = {
            "name": name,
            "description": description,
        }
        if schema:
            tool_def["input_schema"] = schema

        trace.tool_definitions.append(tool_def)

    async def _flush(self, trace: TraceRecord) -> None:
        """Send trace to Tracq API with retry."""
        payload = trace.to_payload()
        last_error: Exception | None = None

        for attempt in range(_MAX_RETRIES):
            try:
                response = await self._http.post("/traces/", json=payload)
                response.raise_for_status()
                logger.debug("Trace %s sent", trace.trace_id)
                await self._emit("on_flush_success", trace=trace)
                return
            except httpx.HTTPStatusError as e:
                last_error = e
                if e.response.status_code < 500:
                    logger.error(
                        "Trace %s rejected: %s",
                        trace.trace_id,
                        e.response.status_code,
                    )
                    return
            except httpx.HTTPError as e:
                last_error = e

            delay = _RETRY_BASE_DELAY * (2**attempt)
            logger.warning(
                "Trace %s: retry %d/%d in %.1fs",
                trace.trace_id,
                attempt + 1,
                _MAX_RETRIES,
                delay,
            )
            await asyncio.sleep(delay)

        logger.error("Trace %s: all retries failed: %s", trace.trace_id, last_error)
        await self._emit("on_flush_error", trace=trace, error=last_error)

    def _flush_sync(self, trace: TraceRecord) -> None:
        """Sync flush for use in non-async contexts."""
        payload = trace.to_payload()
        sync_client = httpx.Client(
            base_url=f"{self._base_url}/api/v1",
            headers={"X-Api-Key": self._api_key},
            timeout=self._timeout,
        )
        try:
            for attempt in range(_MAX_RETRIES):
                try:
                    response = sync_client.post("/traces/", json=payload)
                    response.raise_for_status()
                    logger.debug("Trace %s sent (sync)", trace.trace_id)
                    return
                except httpx.HTTPStatusError as e:
                    if e.response.status_code < 500:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(_RETRY_BASE_DELAY * (2**attempt))
        finally:
            sync_client.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncLogRun:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()


def _capture_input(args: tuple, kwargs: dict) -> str:
    """Capture function input from both args and kwargs."""
    parts = []
    if args:
        parts.append(str(args[0]))
    if kwargs:
        relevant = {k: v for k, v in kwargs.items() if k not in ("self", "cls")}
        if relevant:
            parts.append(str(relevant))
    return " ".join(parts) if parts else ""
