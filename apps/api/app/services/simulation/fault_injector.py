"""Semantic fault injection for tool responses.

Not just HTTP status codes — real, meaningful faults that test
whether an agent can handle the messy reality of production tools.
"""

from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta
from typing import Any

from app.services.simulation.types import FaultType


class FaultInjector:
    """Applies semantic faults to tool responses."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()

    def inject(
        self,
        response: dict[str, Any],
        fault_type: FaultType,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], int]:
        """Apply a fault to a captured tool response.

        Returns (faulted_response, http_status_code).
        """
        params = params or {}

        match fault_type:
            case FaultType.TIMEOUT:
                return {"error": "Gateway Timeout", "message": "upstream timed out"}, 504

            case FaultType.RATE_LIMIT:
                retry_after = params.get("retry_after_s", 30)
                return {
                    "error": "Too Many Requests",
                    "message": f"Rate limit exceeded. Retry after {retry_after}s",
                    "retry_after": retry_after,
                }, 429

            case FaultType.PERMISSION_DENIED:
                return {
                    "error": "Forbidden",
                    "message": "Insufficient permissions for this operation",
                    "required_scope": params.get("required_scope", "write"),
                }, 403

            case FaultType.SERVER_ERROR:
                return {
                    "error": "Internal Server Error",
                    "message": "An unexpected error occurred",
                    "trace_id": f"err_{self.rng.randint(10000, 99999)}",
                }, 500

            case FaultType.WRONG_DATA:
                return self._inject_wrong_data(response), 200

            case FaultType.MISSING_FIELDS:
                return self._inject_missing_fields(response), 200

            case FaultType.STALE_DATA:
                return self._inject_stale_data(response), 200

            case FaultType.SCHEMA_DRIFT:
                return self._inject_schema_drift(response), 200

            case FaultType.EMPTY_RESPONSE:
                return self._inject_empty_response(response), 200

            case FaultType.TYPE_MISMATCH:
                return self._inject_type_mismatch(response), 200

            case FaultType.PARTIAL_FAILURE:
                return self._inject_partial_failure(response), 207

            case FaultType.SLOW_RESPONSE:
                return copy.deepcopy(response), 200

            case _:
                return copy.deepcopy(response), 200

    def _inject_wrong_data(self, response: dict) -> dict:
        """Valid schema, plausible but wrong values."""
        mutated = copy.deepcopy(response)
        for key, value in mutated.items():
            if self.rng.random() < 0.5:
                continue
            if isinstance(value, str) and len(value) > 0:
                mutated[key] = self._mutate_string(value)
            elif isinstance(value, bool):
                mutated[key] = not value
            elif isinstance(value, int):
                mutated[key] = value * self.rng.randint(2, 10)
            elif isinstance(value, float):
                mutated[key] = round(value * self.rng.uniform(1.5, 5.0), 4)
            elif isinstance(value, list) and len(value) > 0:
                self.rng.shuffle(mutated[key])
        return mutated

    def _inject_missing_fields(self, response: dict) -> dict:
        """Drop 30-70% of top-level keys."""
        if len(response) <= 1:
            return {}
        keys = list(response.keys())
        drop_count = max(1, int(len(keys) * self.rng.uniform(0.3, 0.7)))
        drop_keys = self.rng.sample(keys, drop_count)
        return {k: v for k, v in response.items() if k not in drop_keys}

    def _inject_stale_data(self, response: dict) -> dict:
        """Backdate timestamps, decrement version numbers."""
        mutated = copy.deepcopy(response)
        for key, value in mutated.items():
            if isinstance(value, str) and self._looks_like_timestamp(value):
                try:
                    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                    stale_dt = dt - timedelta(days=self.rng.randint(7, 90))
                    mutated[key] = stale_dt.isoformat()
                except ValueError:
                    pass
            elif key in ("version", "v", "rev", "revision") and isinstance(value, int):
                mutated[key] = max(0, value - self.rng.randint(1, 5))
        return mutated

    def _inject_schema_drift(self, response: dict) -> dict:
        """Rename fields, add unexpected fields."""
        mutated = copy.deepcopy(response)
        keys = list(mutated.keys())
        if keys:
            rename_key = self.rng.choice(keys)
            mutated[f"{rename_key}_v2"] = mutated.pop(rename_key)
        mutated["_deprecated_field"] = True
        mutated["_api_version"] = "2.0-beta"
        return mutated

    def _inject_empty_response(self, response: dict) -> dict:
        """Return valid but empty result."""
        empty: dict[str, Any] = {}
        for key, value in response.items():
            if isinstance(value, list):
                empty[key] = []
            elif isinstance(value, dict):
                empty[key] = {}
            elif isinstance(value, str):
                empty[key] = ""
            elif isinstance(value, (int, float)):
                empty[key] = 0
            elif isinstance(value, bool):
                empty[key] = False
            else:
                empty[key] = None
        return empty

    def _inject_type_mismatch(self, response: dict) -> dict:
        """Convert 1-2 values to wrong types."""
        mutated = copy.deepcopy(response)
        keys = [k for k in mutated if mutated[k] is not None]
        if not keys:
            return mutated
        targets = self.rng.sample(keys, min(2, len(keys)))
        for key in targets:
            value = mutated[key]
            if isinstance(value, int):
                mutated[key] = str(value)
            elif isinstance(value, str):
                try:
                    mutated[key] = int(value) if value.isdigit() else [value]
                except (ValueError, TypeError):
                    mutated[key] = [value]
            elif isinstance(value, list):
                mutated[key] = value[0] if value else None
            elif isinstance(value, bool):
                mutated[key] = str(value).lower()
        return mutated

    def _inject_partial_failure(self, response: dict) -> dict:
        """For batch operations — some items succeed, some fail."""
        mutated = copy.deepcopy(response)
        for _key, value in mutated.items():
            if isinstance(value, list) and len(value) > 1:
                fail_idx = self.rng.randint(0, len(value) - 1)
                if isinstance(value[fail_idx], dict):
                    value[fail_idx] = {
                        "error": "partial_failure",
                        "message": "Operation failed for this item",
                    }
                else:
                    value[fail_idx] = None
        mutated["_partial_errors"] = True
        return mutated

    def _mutate_string(self, s: str) -> str:
        """Generate a plausible but wrong string value."""
        if "@" in s:
            return f"wrong_{self.rng.randint(1000, 9999)}@example.com"
        if s.startswith("http"):
            return "https://api.example.com/not-found"
        if len(s) > 10:
            words = s.split()
            if len(words) > 2:
                self.rng.shuffle(words)
                return " ".join(words)
        return f"{s}_WRONG"

    @staticmethod
    def _looks_like_timestamp(s: str) -> bool:
        return len(s) > 15 and ("T" in s or "-" in s) and any(c.isdigit() for c in s[:4])
