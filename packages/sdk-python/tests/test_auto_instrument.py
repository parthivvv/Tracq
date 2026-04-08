"""Tests for auto-instrumentation module.

Tests framework detection, OTel provider setup, and instrumentor activation.
Does NOT require any AI framework to be installed.
"""

from __future__ import annotations

from unittest.mock import patch

from tracq.auto_instrument import _is_installed


def test_is_installed_detects_stdlib():
    """Should detect installed stdlib modules."""
    assert _is_installed("json") is True
    assert _is_installed("os") is True


def test_is_installed_missing():
    """Should return False for non-existent packages."""
    assert _is_installed("nonexistent_package_xyz_12345") is False


def test_init_without_api_key_warns():
    """init() without API key should warn and return early."""
    import tracq.auto_instrument as mod

    # Reset the initialized flag
    original = mod._initialized
    mod._initialized = False

    with patch.dict("os.environ", {}, clear=True), patch.object(mod, "logger") as mock_logger:
        mod.init(api_key="", base_url="http://localhost:9999")
        mock_logger.warning.assert_called_once()
        assert "no API key" in str(mock_logger.warning.call_args)

    mod._initialized = original


def test_init_sets_initialized_flag():
    """init() sets the _initialized flag to prevent double init."""
    import tracq.auto_instrument as mod

    original = mod._initialized
    mod._initialized = False

    with (
        patch.dict("os.environ", {"TRACQ_API_KEY": "tr_test"}, clear=False),
        patch("tracq.auto_instrument.TracqSpanExporter"),
        patch("tracq.auto_instrument.TracerProvider"),
        patch("tracq.auto_instrument.BatchSpanProcessor"),
        patch("opentelemetry.trace.set_tracer_provider"),
    ):
        mod.init(api_key="tr_test", base_url="http://localhost:9999")
        assert mod._initialized is True

    mod._initialized = original


def test_init_idempotent():
    """Calling init() twice should be safe (no-op on second call)."""
    import tracq.auto_instrument as mod

    original = mod._initialized
    mod._initialized = True  # Simulate already initialized

    # This should return immediately without doing anything
    mod.init(api_key="tr_test")

    mod._initialized = original
