"""Core Tracq SDK client."""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

import httpx

from tracq.types import (
    LLMCallRecord,
    ToolCallRecord,
    TraceRecord,
    _now,
)

logger = logging.getLogger("tracq")


class LogRun:
    """Tracq SDK client.

    Usage:
        lr = LogRun(api_key="tr_xxx")

        @lr.trace("my-agent", system_prompt=PROMPT, tool_schemas=TOOLS)
        def handle_request(input):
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
        self._current_trace: TraceRecord | None = None
        self._http = httpx.Client(
            base_url=f"{self._base_url}/api/v1",
            headers={"X-Api-Key": api_key},
            timeout=timeout,
        )
        self._turn_counter = 0
        self._hooks: dict[str, list[Callable]] = {
            "on_trace_start": [],
            "on_trace_end": [],
            "on_flush_success": [],
            "on_flush_error": [],
        }

    def on(self, event: str, callback: Callable) -> None:
        """Register a hook for a lifecycle event.

        Valid events: on_trace_start, on_trace_end, on_flush_success, on_flush_error.
        """
        if event not in self._hooks:
            valid = ", ".join(self._hooks)
            raise ValueError(f"Unknown event '{event}'. Valid events: {valid}")
        self._hooks[event].append(callback)

    def _emit_sync(self, event: str, **kwargs: Any) -> None:
        """Fire hooks synchronously. Exceptions are caught."""
        for cb in self._hooks.get(event, []):
            try:
                cb(**kwargs)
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
    ):
        """Decorator that wraps a function as a traced agent execution.

        Usage:
            @lr.trace("support-agent",
                system_prompt=SYSTEM_PROMPT,
                tool_schemas=TOOL_DEFINITIONS,
                session_id=session.id)
            def handle(input):
                ...
        """

        def decorator(func):
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                full_input = str(args[0]) if args else ""
                self._current_trace = TraceRecord(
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
                self._turn_counter = 0
                self._emit_sync("on_trace_start", trace=self._current_trace)

                try:
                    result = func(*args, **kwargs)
                    full_output = str(result)
                    self._current_trace.full_output = full_output
                    self._current_trace.output_preview = full_output[:500]
                    return result
                except Exception as e:
                    self._current_trace.status = "error"
                    self._current_trace.full_output = str(e)
                    self._current_trace.output_preview = str(e)[:500]
                    raise
                finally:
                    self._current_trace.ended_at = _now()
                    self._emit_sync("on_trace_end", trace=self._current_trace)
                    self._flush(self._current_trace)
                    self._current_trace = None

            return wrapper

        return decorator

    @contextmanager
    def start_trace(
        self,
        agent_name: str,
        name: str = "",
        system_prompt: str = "",
        tool_schemas: list[dict[str, Any]] | None = None,
        session_id: str = "",
        turn: int = 0,
        agent_version: str = "",
    ) -> Generator[TraceRecord, None, None]:
        """Context manager for manual trace management.

        Usage:
            with lr.start_trace("my-agent", system_prompt=PROMPT) as trace:
                trace.full_input = "user query"
                lr.tool_call("search", input={"q": "test"})
                lr.llm_call("gpt-4o", messages=[...], response_content=[...])
                trace.full_output = "result"
        """
        trace = TraceRecord(
            agent_name=agent_name,
            name=name,
            system_prompt=system_prompt,
            tool_definitions=tool_schemas or [],
            session_id=session_id,
            conversation_turn=turn,
            agent_version=agent_version,
        )
        self._current_trace = trace
        self._turn_counter = 0
        try:
            yield trace
        except Exception as e:
            trace.status = "error"
            trace.full_output = str(e)
            trace.output_preview = str(e)[:500]
            raise
        finally:
            trace.ended_at = _now()
            self._flush(trace)
            self._current_trace = None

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
    ) -> ToolCallRecord:
        """Record a tool call within the current trace."""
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
        )
        record.ended_at = _now()

        if self._current_trace:
            self._current_trace.tool_calls.append(record)
        else:
            logger.warning("tool_call() called outside of a trace context")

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
        """Record an LLM call within the current trace.

        For full simulation fidelity, pass messages and response_content.
        """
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
        self._turn_counter += 1

        if self._current_trace:
            self._current_trace.llm_calls.append(record)
        else:
            logger.warning("llm_call() called outside of a trace context")

        return record

    def _flush(self, trace: TraceRecord) -> None:
        """Send trace to the Tracq API."""
        payload = trace.to_payload()
        try:
            response = self._http.post("/traces/", json=payload)
            response.raise_for_status()
            logger.debug("Trace %s sent successfully", trace.trace_id)
            self._emit_sync("on_flush_success", trace=trace)
        except httpx.HTTPStatusError as e:
            logger.error(
                "Failed to send trace %s: %s %s",
                trace.trace_id,
                e.response.status_code,
                e.response.text,
            )
            self._emit_sync("on_flush_error", trace=trace, error=e)
        except httpx.HTTPError as e:
            logger.error("Failed to send trace %s: %s", trace.trace_id, e)
            self._emit_sync("on_flush_error", trace=trace, error=e)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> LogRun:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()
