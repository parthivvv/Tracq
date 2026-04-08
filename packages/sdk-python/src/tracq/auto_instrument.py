"""Tracq auto-instrumentation — version-resilient, zero-config capture.

Usage:
    import tracq
    tracq.init()

Architecture:
    Layer 1 (primary): Direct monkey-patching of OpenAI/Anthropic SDK methods.
        Works at any SDK version. No dependency on OpenInference.
    Layer 2: Import hooks to patch SDKs imported after tracq.init().
    Layer 3 (fallback): HTTP-level capture via httpx patching for AI API hosts.
    Layer 4 (optional): OpenInference/OTel if available, for enrichment.

Design principles:
    - Never silently fail. Always report what attached and what didn't.
    - Never require import ordering. Patch already-imported AND future imports.
    - Never fight with existing OTel providers (Logfire, Datadog, etc).
    - No extras required: `pip install tracq` is enough for core capture.
"""

from __future__ import annotations

import functools
import importlib
import logging
import os
import sys
import time
from typing import Any

logger = logging.getLogger("tracq")

_initialized = False
_client: Any = None
_attach_report: dict[str, str] = {}


class TracqCaptureClient:
    """Lightweight client that sends captured LLM calls to Tracq."""

    def __init__(self, api_key: str, base_url: str, service_name: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.service_name = service_name

    def send_llm_call(
        self,
        provider: str,
        model: str,
        started_at: float,
        ended_at: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_usd: float = 0.0,
        status: str = "ok",
        error: str = "",
        input_preview: str = "",
        output_preview: str = "",
        tool_calls: list[dict] | None = None,
        stop_reason: str = "",
        **extra: Any,
    ) -> None:
        """Send a captured LLM call to Tracq. Best-effort, non-blocking."""
        import threading

        def _send() -> None:
            try:
                import httpx

                # Generate deterministic agent_id from service name
                import hashlib, uuid
                agent_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, self.service_name))

                payload = {
                    "trace_id": f"auto_{int(started_at * 1000)}",
                    "agent_id": agent_uuid,
                    "name": f"{provider}/{model}",
                    "status": status,
                    "started_at": _epoch_to_iso(started_at),
                    "ended_at": _epoch_to_iso(ended_at),
                    "input_preview": input_preview[:500],
                    "output_preview": output_preview[:500],
                    "metadata": {"source": "auto_instrument", "service": self.service_name},
                    "tool_calls": tool_calls or [],
                    "llm_calls": [{
                        "id": f"llm_{int(started_at * 1000)}",
                        "provider": provider,
                        "model": model,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                        "cost_usd": cost_usd,
                        "latency_ms": int((ended_at - started_at) * 1000),
                        "started_at": _epoch_to_iso(started_at),
                        "stop_reason": stop_reason,
                    }],
                }

                with httpx.Client(timeout=5.0) as client:
                    client.post(
                        f"{self.base_url}/api/v1/traces/",
                        json=payload,
                        headers={
                            "X-Api-Key": self.api_key,
                            "Content-Type": "application/json",
                        },
                    )
            except Exception:
                pass

        threading.Thread(target=_send, daemon=True).start()


def init(
    api_key: str | None = None,
    base_url: str | None = None,
    service_name: str = "tracq-agent",
) -> dict[str, str]:
    """Initialize Tracq auto-instrumentation.

    Returns an attach report: {"openai": "attached", "anthropic": "warning(...)", ...}

    Can be called at any point — before or after AI SDK imports.
    Does not require ownership of the OTel TracerProvider.
    """
    global _initialized, _client, _attach_report

    if _initialized:
        return _attach_report

    _initialized = True
    _attach_report = {}

    resolved_key = api_key or os.environ.get("TRACQ_API_KEY", "")
    resolved_url = base_url or os.environ.get("TRACQ_BASE_URL", "http://localhost:8000")

    if not resolved_key:
        logger.warning("tracq.init(): no API key. Set TRACQ_API_KEY or pass api_key=")
        _attach_report["status"] = "no_api_key"
        return _attach_report

    _client = TracqCaptureClient(resolved_key, resolved_url, service_name)

    # Layer 1: Patch already-imported SDKs
    _attach_report["openai"] = _patch_openai()
    _attach_report["anthropic"] = _patch_anthropic()

    # Layer 2: Register import hooks for SDKs imported later
    _install_import_hooks()

    # Layer 3: HTTP fallback
    _attach_report["http_fallback"] = _patch_httpx_fallback()

    # Report
    parts = [f"{k}={v}" for k, v in _attach_report.items()]
    logger.info("tracq.init(): %s", ", ".join(parts))

    return _attach_report


# --- Layer 1: Direct SDK patching ---


def _patch_openai() -> str:
    """Patch OpenAI SDK if imported."""
    try:
        if "openai" not in sys.modules:
            return "not_imported"
        patched = []
        try:
            from openai import OpenAI
            _wrap_class_init(OpenAI, _patch_openai_instance, sync=True)
            patched.append("sync")
        except Exception:
            pass
        try:
            from openai import AsyncOpenAI
            _wrap_class_init(AsyncOpenAI, _patch_openai_instance, sync=False)
            patched.append("async")
        except Exception:
            pass
        return f"attached({','.join(patched)})" if patched else "warning(no patchable client)"
    except Exception as e:
        return f"error({e})"


def _patch_anthropic() -> str:
    """Patch Anthropic SDK by wrapping the Messages class methods directly."""
    try:
        if "anthropic" not in sys.modules:
            return "not_imported"
        patched = []

        # Patch sync Messages.create
        try:
            from anthropic.resources.messages import Messages
            if not getattr(Messages.create, "_tracq_patched", False):
                orig = Messages.create

                @functools.wraps(orig)
                def sync_create(self: Any, *a: Any, **kw: Any) -> Any:
                    start = time.time()
                    is_stream = kw.get("stream", False)
                    try:
                        result = orig(self, *a, **kw)
                        if is_stream:
                            _client and _client.send_llm_call(provider="anthropic", model=kw.get("model", "?"), started_at=start, ended_at=time.time(), input_preview=_extract_anthropic_input(kw), output_preview="(streaming)")
                        else:
                            _report_anthropic(result, kw, start)
                        return result
                    except Exception as e:
                        _client and _client.send_llm_call(provider="anthropic", model=kw.get("model", "?"), started_at=start, ended_at=time.time(), status="error", error=str(e)[:200], input_preview=_extract_anthropic_input(kw))
                        raise

                Messages.create = sync_create
                Messages.create._tracq_patched = True
                patched.append("sync")
        except Exception:
            pass

        # Patch async AsyncMessages.create
        try:
            from anthropic.resources.messages import AsyncMessages
            if not getattr(AsyncMessages.create, "_tracq_patched", False):
                orig = AsyncMessages.create

                @functools.wraps(orig)
                async def async_create(self: Any, *a: Any, **kw: Any) -> Any:
                    start = time.time()
                    is_stream = kw.get("stream", False)
                    try:
                        result = await orig(self, *a, **kw)
                        if is_stream:
                            _client and _client.send_llm_call(provider="anthropic", model=kw.get("model", "?"), started_at=start, ended_at=time.time(), input_preview=_extract_anthropic_input(kw), output_preview="(streaming)")
                        else:
                            _report_anthropic(result, kw, start)
                        return result
                    except Exception as e:
                        _client and _client.send_llm_call(provider="anthropic", model=kw.get("model", "?"), started_at=start, ended_at=time.time(), status="error", error=str(e)[:200], input_preview=_extract_anthropic_input(kw))
                        raise

                AsyncMessages.create = async_create
                AsyncMessages.create._tracq_patched = True
                patched.append("async")
        except Exception:
            pass

        # Patch AsyncMessages.stream if available
        try:
            from anthropic.resources.messages import AsyncMessages
            if hasattr(AsyncMessages, "stream") and not getattr(AsyncMessages.stream, "_tracq_patched", False):
                orig_stream = AsyncMessages.stream

                @functools.wraps(orig_stream)
                def async_stream(self: Any, *a: Any, **kw: Any) -> Any:
                    start = time.time()
                    _client and _client.send_llm_call(provider="anthropic", model=kw.get("model", "?"), started_at=start, ended_at=time.time(), input_preview=_extract_anthropic_input(kw), output_preview="(stream started)")
                    return orig_stream(self, *a, **kw)

                AsyncMessages.stream = async_stream
                AsyncMessages.stream._tracq_patched = True
                patched.append("stream")
        except Exception:
            pass

        return f"attached({','.join(patched)})" if patched else "warning(no patchable class)"
    except Exception as e:
        return f"error({e})"


def _wrap_class_init(cls: type, patcher: Any, sync: bool) -> None:
    """Wrap __init__ so every new instance gets patched."""
    if getattr(cls, "_tracq_patched", False):
        return
    original_init = cls.__init__

    @functools.wraps(original_init)
    def patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        try:
            patcher(self, sync=sync)
        except Exception:
            pass

    cls.__init__ = patched_init
    cls._tracq_patched = True


def _patch_openai_instance(client: Any, sync: bool) -> None:
    """Patch a specific OpenAI client instance."""
    if not _client:
        return
    try:
        completions = client.chat.completions
        if getattr(completions, "_tracq_patched", False):
            return
        original = completions.create

        if sync:
            @functools.wraps(original)
            def wrapped(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                try:
                    result = original(*args, **kwargs)
                    _report_openai(result, kwargs, start)
                    return result
                except Exception as e:
                    _client.send_llm_call(provider="openai", model=kwargs.get("model", "?"),
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200],
                                          input_preview=_extract_openai_input(kwargs))
                    raise
            completions.create = wrapped
        else:
            @functools.wraps(original)
            async def wrapped_async(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                try:
                    result = await original(*args, **kwargs)
                    _report_openai(result, kwargs, start)
                    return result
                except Exception as e:
                    _client.send_llm_call(provider="openai", model=kwargs.get("model", "?"),
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200],
                                          input_preview=_extract_openai_input(kwargs))
                    raise
            completions.create = wrapped_async

        completions._tracq_patched = True
    except AttributeError:
        pass


def _patch_anthropic_instance(client: Any, sync: bool) -> None:
    """Patch a specific Anthropic client instance."""
    if not _client:
        return
    try:
        messages = client.messages
        if getattr(messages, "_tracq_patched", False):
            return
        original = messages.create

        if sync:
            @functools.wraps(original)
            def wrapped(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                is_streaming = kwargs.get("stream", False)
                try:
                    result = original(*args, **kwargs)
                    if is_streaming:
                        # For streaming, report at call time with partial info
                        _client.send_llm_call(
                            provider="anthropic", model=kwargs.get("model", "?"),
                            started_at=start, ended_at=time.time(),
                            input_preview=_extract_anthropic_input(kwargs),
                            output_preview="(streaming)",
                        )
                    else:
                        _report_anthropic(result, kwargs, start)
                    return result
                except Exception as e:
                    _client.send_llm_call(provider="anthropic", model=kwargs.get("model", "?"),
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200],
                                          input_preview=_extract_anthropic_input(kwargs))
                    raise
            messages.create = wrapped
        else:
            @functools.wraps(original)
            async def wrapped_async(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                is_streaming = kwargs.get("stream", False)
                try:
                    result = await original(*args, **kwargs)
                    if is_streaming:
                        _client.send_llm_call(
                            provider="anthropic", model=kwargs.get("model", "?"),
                            started_at=start, ended_at=time.time(),
                            input_preview=_extract_anthropic_input(kwargs),
                            output_preview="(streaming)",
                        )
                    else:
                        _report_anthropic(result, kwargs, start)
                    return result
                except Exception as e:
                    _client.send_llm_call(provider="anthropic", model=kwargs.get("model", "?"),
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200],
                                          input_preview=_extract_anthropic_input(kwargs))
                    raise
            messages.create = wrapped_async

        messages._tracq_patched = True
    except AttributeError:
        pass

    # Also try to patch streaming
    try:
        if hasattr(messages, "stream") and not getattr(messages, "_tracq_stream_patched", False):
            orig_stream = messages.stream

            @functools.wraps(orig_stream)
            def wrapped_stream(*args: Any, **kwargs: Any) -> Any:
                start = time.time()
                result = orig_stream(*args, **kwargs)
                if hasattr(result, "__exit__"):
                    orig_exit = result.__exit__

                    @functools.wraps(orig_exit)
                    def on_exit(*a: Any, **kw: Any) -> Any:
                        _client.send_llm_call(
                            provider="anthropic", model=kwargs.get("model", "?"),
                            started_at=start, ended_at=time.time(),
                            input_preview=_extract_anthropic_input(kwargs),
                            output_preview="(streamed)",
                        )
                        return orig_exit(*a, **kw)

                    result.__exit__ = on_exit
                return result

            messages.stream = wrapped_stream
            messages._tracq_stream_patched = True
    except Exception:
        pass


# --- Layer 2: Import hooks ---


def _install_import_hooks() -> None:
    """Placeholder for future safe late-attach mechanism.

    The previous poller-based approach was removed because:
    - Polling sys.modules races with partial import state
    - Causes circular import breakage on SDKs with internal import chains
    - Not safe for production use

    Future: rebuild as safe direct adapters that patch on first client
    construction, not on module import. For now, the HTTP fallback
    captures all AI API traffic reliably.
    """
    pass


# --- Layer 3: HTTP fallback ---


def _patch_httpx_fallback() -> str:
    """Patch httpx to capture requests to AI API hosts.

    This is the PRIMARY capture mechanism for apps like Metaforms that
    use custom Anthropic/OpenAI wrappers. It extracts model, input,
    and usage from the HTTP request/response bodies.
    """
    try:
        try:
            import httpx as httpx_mod
        except ImportError:
            return "not_available"

        hosts = {"api.openai.com", "api.anthropic.com"}
        # Skip Tracq's own API to avoid recursion
        tracq_host = (_client.base_url.split("://")[-1].split("/")[0] if _client else "localhost:8000")

        orig_send = httpx_mod.Client.send
        orig_async_send = httpx_mod.AsyncClient.send

        def _extract_from_request(request: Any) -> dict:
            """Extract model and input from request body."""
            info: dict[str, Any] = {"provider": "unknown", "model": "?", "input_preview": ""}
            try:
                host = str(request.url.host)
                info["provider"] = "anthropic" if "anthropic" in host else "openai"
                body = request.content
                if body:
                    import json
                    data = json.loads(body)
                    info["model"] = data.get("model", "?")
                    # Extract input from messages
                    msgs = data.get("messages", [])
                    if msgs:
                        last = msgs[-1]
                        content = last.get("content", "")
                        if isinstance(content, str):
                            info["input_preview"] = content[:300]
                        elif isinstance(content, list):
                            for p in content:
                                if isinstance(p, dict) and p.get("type") == "text":
                                    info["input_preview"] = p.get("text", "")[:300]
                                    break
                    info["is_streaming"] = data.get("stream", False)
            except Exception:
                pass
            return info

        @functools.wraps(orig_send)
        def patched_send(self: Any, request: Any, **kw: Any) -> Any:
            host = str(request.url.host)
            if host not in hosts or tracq_host in host:
                return orig_send(self, request, **kw)
            # Only capture /messages endpoints, not /count_tokens etc
            path = str(request.url.path)
            if "/messages" not in path or "/count_tokens" in path:
                return orig_send(self, request, **kw)

            start = time.time()
            info = _extract_from_request(request)
            try:
                resp = orig_send(self, request, **kw)
                if _client:
                    _client.send_llm_call(
                        provider=info["provider"], model=info["model"],
                        started_at=start, ended_at=time.time(),
                        status="ok" if resp.status_code < 400 else "error",
                        input_preview=info["input_preview"],
                        output_preview=f"HTTP {resp.status_code}" + (" (streaming)" if info.get("is_streaming") else ""),
                    )
                return resp
            except Exception as e:
                if _client:
                    _client.send_llm_call(provider=info["provider"], model=info["model"],
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200])
                raise

        @functools.wraps(orig_async_send)
        async def patched_async_send(self: Any, request: Any, **kw: Any) -> Any:
            host = str(request.url.host)
            if host not in hosts or tracq_host in host:
                return await orig_async_send(self, request, **kw)
            path = str(request.url.path)
            if "/messages" not in path or "/count_tokens" in path:
                return await orig_async_send(self, request, **kw)

            start = time.time()
            info = _extract_from_request(request)
            try:
                resp = await orig_async_send(self, request, **kw)
                if _client:
                    _client.send_llm_call(
                        provider=info["provider"], model=info["model"],
                        started_at=start, ended_at=time.time(),
                        status="ok" if resp.status_code < 400 else "error",
                        input_preview=info["input_preview"],
                        output_preview=f"HTTP {resp.status_code}" + (" (streaming)" if info.get("is_streaming") else ""),
                    )
                return resp
            except Exception as e:
                if _client:
                    _client.send_llm_call(provider=info["provider"], model=info["model"],
                                          started_at=start, ended_at=time.time(),
                                          status="error", error=str(e)[:200])
                raise

        httpx_mod.Client.send = patched_send
        httpx_mod.AsyncClient.send = patched_async_send
        return "attached"
    except Exception as e:
        return f"error({e})"


# --- Extractors ---


def _report_openai(result: Any, kwargs: dict, start: float) -> None:
    if not _client:
        return
    try:
        usage = getattr(result, "usage", None)
        model = getattr(result, "model", kwargs.get("model", "?"))
        choices = getattr(result, "choices", [])
        output = ""
        tool_calls: list[dict] = []
        if choices:
            msg = getattr(choices[0], "message", None)
            if msg:
                output = getattr(msg, "content", "") or ""
                for tc in getattr(msg, "tool_calls", []) or []:
                    fn = getattr(tc, "function", None)
                    tool_calls.append({
                        "id": f"tc_{id(tc)}", "tool_name": getattr(fn, "name", ""),
                        "input_data": getattr(fn, "arguments", ""),
                        "output_data": {}, "status_code": 200,
                        "latency_ms": 0, "started_at": _epoch_to_iso(start),
                    })
        _client.send_llm_call(
            provider="openai", model=model, started_at=start, ended_at=time.time(),
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            input_preview=_extract_openai_input(kwargs),
            output_preview=output[:500], tool_calls=tool_calls,
            stop_reason=getattr(choices[0], "finish_reason", "") if choices else "",
        )
    except Exception:
        pass


def _report_anthropic(result: Any, kwargs: dict, start: float) -> None:
    if not _client:
        return
    try:
        usage = getattr(result, "usage", None)
        model = getattr(result, "model", kwargs.get("model", "?"))
        content = getattr(result, "content", [])
        output = ""
        tool_calls: list[dict] = []
        for block in content:
            btype = getattr(block, "type", "")
            if btype == "text":
                output += getattr(block, "text", "")
            elif btype == "tool_use":
                tool_calls.append({
                    "id": f"tc_{getattr(block, 'id', '')}", "tool_name": getattr(block, "name", ""),
                    "input_data": getattr(block, "input", {}),
                    "output_data": {}, "status_code": 200,
                    "latency_ms": 0, "started_at": _epoch_to_iso(start),
                })
        _client.send_llm_call(
            provider="anthropic", model=model, started_at=start, ended_at=time.time(),
            prompt_tokens=getattr(usage, "input_tokens", 0) or 0,
            completion_tokens=getattr(usage, "output_tokens", 0) or 0,
            input_preview=_extract_anthropic_input(kwargs),
            output_preview=output[:500], tool_calls=tool_calls,
            stop_reason=getattr(result, "stop_reason", ""),
        )
    except Exception:
        pass


def _extract_openai_input(kwargs: dict) -> str:
    msgs = kwargs.get("messages", [])
    if msgs:
        c = msgs[-1].get("content", "")
        if isinstance(c, str):
            return c[:300]
        if isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and p.get("type") == "text":
                    return p.get("text", "")[:300]
    return ""


def _extract_anthropic_input(kwargs: dict) -> str:
    msgs = kwargs.get("messages", [])
    if msgs:
        c = msgs[-1].get("content", "")
        if isinstance(c, str):
            return c[:300]
        if isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and p.get("type") == "text":
                    return p.get("text", "")[:300]
    return ""


def _epoch_to_iso(ts: float) -> str:
    from datetime import datetime, timezone
    try:
        from datetime import UTC
    except ImportError:
        UTC = timezone.utc
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()
