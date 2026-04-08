from __future__ import annotations

from enum import Enum

import yaml


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class DiffEntry:
    def __init__(self, path: str, change: str, detail: str, severity: Severity):
        self.path = path
        self.change = change
        self.detail = detail
        self.severity = severity

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "change": self.change,
            "detail": self.detail,
            "severity": self.severity.value,
        }


def diff_contracts(old_yaml: str, new_yaml: str) -> list[dict]:
    """Compute a semantic diff between two agent.yaml contracts.

    Returns a list of DiffEntry dicts with path, change type, detail, and severity.
    """
    old = yaml.safe_load(old_yaml) or {}
    new = yaml.safe_load(new_yaml) or {}

    diffs: list[DiffEntry] = []

    _diff_tools(old.get("tools", []), new.get("tools", []), diffs)
    _diff_llm(old.get("llm", {}), new.get("llm", {}), diffs)
    _diff_budget(old.get("budget", {}), new.get("budget", {}), diffs)
    _diff_slos(old.get("slos", {}), new.get("slos", {}), diffs)
    _diff_routing(old.get("routing", {}), new.get("routing", {}), diffs)

    return [d.to_dict() for d in diffs]


def _diff_tools(old_tools: list, new_tools: list, diffs: list[DiffEntry]) -> None:
    old_by_name = {t["name"]: t for t in old_tools}
    new_by_name = {t["name"]: t for t in new_tools}

    for name in new_by_name:
        if name not in old_by_name:
            tool = new_by_name[name]
            perms = tool.get("permissions", [])
            has_write = "write" in perms or "delete" in perms
            diffs.append(
                DiffEntry(
                    path=f"tools.{name}",
                    change="added",
                    detail=f"New tool added with permissions: {perms}",
                    severity=Severity.CRITICAL if has_write else Severity.WARNING,
                )
            )
        else:
            _diff_tool_detail(name, old_by_name[name], new_by_name[name], diffs)

    for name in old_by_name:
        if name not in new_by_name:
            diffs.append(
                DiffEntry(
                    path=f"tools.{name}",
                    change="removed",
                    detail="Tool removed from contract",
                    severity=Severity.WARNING,
                )
            )


def _diff_tool_detail(
    name: str,
    old: dict,
    new: dict,
    diffs: list[DiffEntry],
) -> None:
    old_perms = set(old.get("permissions", []))
    new_perms = set(new.get("permissions", []))

    added_perms = new_perms - old_perms
    if added_perms:
        has_dangerous = "delete" in added_perms or "write" in added_perms
        diffs.append(
            DiffEntry(
                path=f"tools.{name}.permissions",
                change="widened",
                detail=f"Permissions added: {sorted(added_perms)}",
                severity=Severity.CRITICAL if has_dangerous else Severity.WARNING,
            )
        )

    removed_perms = old_perms - new_perms
    if removed_perms:
        diffs.append(
            DiffEntry(
                path=f"tools.{name}.permissions",
                change="narrowed",
                detail=f"Permissions removed: {sorted(removed_perms)}",
                severity=Severity.INFO,
            )
        )

    old_timeout = old.get("timeout_ms", 5000)
    new_timeout = new.get("timeout_ms", 5000)
    if new_timeout != old_timeout:
        diffs.append(
            DiffEntry(
                path=f"tools.{name}.timeout_ms",
                change="modified",
                detail=f"{old_timeout}ms -> {new_timeout}ms",
                severity=Severity.INFO,
            )
        )


def _diff_llm(old: dict, new: dict, diffs: list[DiffEntry]) -> None:
    old_models = set(old.get("models", []))
    new_models = set(new.get("models", []))

    added = new_models - old_models
    if added:
        diffs.append(
            DiffEntry(
                path="llm.models",
                change="added",
                detail=f"Models added: {sorted(added)}",
                severity=Severity.INFO,
            )
        )

    removed = old_models - new_models
    if removed:
        diffs.append(
            DiffEntry(
                path="llm.models",
                change="removed",
                detail=f"Models removed: {sorted(removed)}",
                severity=Severity.WARNING,
            )
        )

    old_max = old.get("max_tokens_per_call", 4096)
    new_max = new.get("max_tokens_per_call", 4096)
    if new_max > old_max:
        diffs.append(
            DiffEntry(
                path="llm.max_tokens_per_call",
                change="increased",
                detail=f"{old_max} -> {new_max}",
                severity=Severity.WARNING if new_max > old_max * 2 else Severity.INFO,
            )
        )


def _diff_budget(old: dict, new: dict, diffs: list[DiffEntry]) -> None:
    old_max = old.get("max_cost_per_trace_usd", 1.0)
    new_max = new.get("max_cost_per_trace_usd", 1.0)
    if new_max > old_max:
        pct = round((new_max - old_max) / max(old_max, 0.001) * 100, 1)
        diffs.append(
            DiffEntry(
                path="budget.max_cost_per_trace_usd",
                change="increased",
                detail=f"${old_max} -> ${new_max} (+{pct}%)",
                severity=Severity.CRITICAL if pct > 50 else Severity.WARNING,
            )
        )

    old_monthly = old.get("max_monthly_spend_usd", 10000)
    new_monthly = new.get("max_monthly_spend_usd", 10000)
    if new_monthly > old_monthly:
        pct = round((new_monthly - old_monthly) / max(old_monthly, 1) * 100, 1)
        diffs.append(
            DiffEntry(
                path="budget.max_monthly_spend_usd",
                change="increased",
                detail=f"${old_monthly} -> ${new_monthly} (+{pct}%)",
                severity=Severity.CRITICAL if pct > 30 else Severity.WARNING,
            )
        )


def _diff_slos(old: dict, new: dict, diffs: list[DiffEntry]) -> None:
    for metric in ["success_rate", "p95_latency_ms", "cost_per_success_usd"]:
        old_slo = old.get(metric, {})
        new_slo = new.get(metric, {})

        if not old_slo and new_slo:
            diffs.append(
                DiffEntry(
                    path=f"slos.{metric}",
                    change="added",
                    detail=f"New SLO: target={new_slo.get('target')}",
                    severity=Severity.INFO,
                )
            )
            continue

        if old_slo and not new_slo:
            diffs.append(
                DiffEntry(
                    path=f"slos.{metric}",
                    change="removed",
                    detail="SLO removed",
                    severity=Severity.CRITICAL,
                )
            )
            continue

        old_target = old_slo.get("target", 0)
        new_target = new_slo.get("target", 0)

        if old_target and new_target and old_target != new_target:
            is_relaxed = _is_slo_relaxed(metric, old_target, new_target)
            direction = "relaxed" if is_relaxed else "tightened"
            severity = Severity.WARNING if direction == "relaxed" else Severity.INFO
            diffs.append(
                DiffEntry(
                    path=f"slos.{metric}.target",
                    change=direction,
                    detail=f"{old_target} -> {new_target}",
                    severity=severity,
                )
            )


def _diff_routing(old: dict, new: dict, diffs: list[DiffEntry]) -> None:
    old_steps = old.get("max_steps", 15)
    new_steps = new.get("max_steps", 15)
    if new_steps > old_steps:
        diffs.append(
            DiffEntry(
                path="routing.max_steps",
                change="increased",
                detail=f"{old_steps} -> {new_steps}",
                severity=Severity.WARNING if new_steps > old_steps * 2 else Severity.INFO,
            )
        )


def _is_slo_relaxed(metric: str, old_val: float, new_val: float) -> bool:
    if metric == "success_rate":
        return new_val < old_val
    return new_val > old_val
