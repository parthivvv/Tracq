"""Deterministic diff classifier.

Classifies changed files into agent-relevant categories using
file path patterns and patch content heuristics. No LLM calls.

Categories:
- prompt_change: system prompts, instruction templates
- tool_schema_change: tool definitions, function schemas
- tool_permission_change: permission configs, API key scopes
- model_provider_change: model names, provider configs
- retrieval_config_change: index configs, embedding configs, RAG settings
- memory_state_change: memory/context configs, session settings
- budget_economic_change: cost limits, budgets, rate limits
- contract_change: agent.yaml, contract definitions
- runtime_dependency_change: requirements, lockfiles, Dockerfiles
- unknown: unclassified (honest about what we can't determine)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.change_intelligence.glob_matcher import path_matches as _path_matches


@dataclass
class FileClassification:
    """Classification result for a single changed file."""

    file_path: str
    change_type: str  # added, modified, removed, renamed
    categories: list[dict[str, Any]] = field(default_factory=list)
    # Each category: {"category": "...", "confidence": 0.0-1.0, "reason": "..."}


# --- Path-based rules ---
# Each rule: (glob patterns, category, confidence, reason template)

_PATH_RULES: list[tuple[list[str], str, float, str]] = [
    # Prompts
    (
        ["**/prompts/**", "**/prompt*", "**/*system_prompt*", "**/*instructions*",
         "**/*template*.txt", "**/*template*.md", "**/*template*.jinja*"],
        "prompt_change",
        0.9,
        "File path matches prompt/instruction pattern: {path}",
    ),
    # Tool schemas
    (
        ["**/tools/**/*.json", "**/tools/**/*.yaml", "**/tools/**/*.yml",
         "**/*tool_schema*", "**/*function_schema*", "**/*tool_def*"],
        "tool_schema_change",
        0.9,
        "File path matches tool schema pattern: {path}",
    ),
    # Contracts
    (
        ["**/agent.yaml", "**/agent.yml", "**/contract.yaml", "**/contract.yml",
         "**/*contract*", "**/contracts/**"],
        "contract_change",
        0.95,
        "File path matches contract pattern: {path}",
    ),
    # Model/provider configs
    (
        ["**/model_config*", "**/llm_config*", "**/provider_config*",
         "**/*model*.yaml", "**/*model*.yml", "**/*model*.json"],
        "model_provider_change",
        0.85,
        "File path matches model/provider config pattern: {path}",
    ),
    # Retrieval/index configs
    (
        ["**/retrieval/**", "**/rag/**", "**/index/**", "**/embedding/**",
         "**/*retrieval*", "**/*vector*", "**/*index_config*"],
        "retrieval_config_change",
        0.85,
        "File path matches retrieval/index pattern: {path}",
    ),
    # Memory/state configs
    (
        ["**/memory/**", "**/*memory_config*", "**/*session_config*",
         "**/*context_config*", "**/*state_config*"],
        "memory_state_change",
        0.85,
        "File path matches memory/state pattern: {path}",
    ),
    # Budget/economic configs
    (
        ["**/budget*", "**/pricing*", "**/rate_limit*", "**/cost*",
         "**/*budget*.yaml", "**/*budget*.json"],
        "budget_economic_change",
        0.85,
        "File path matches budget/economic pattern: {path}",
    ),
    # Permission configs
    (
        ["**/permissions/**", "**/*permission*", "**/*access_control*",
         "**/*auth_config*", "**/*scopes*"],
        "tool_permission_change",
        0.85,
        "File path matches permission pattern: {path}",
    ),
    # Runtime dependencies
    (
        ["**/requirements*.txt", "**/Pipfile*", "**/pyproject.toml",
         "**/package.json", "**/package-lock.json", "**/yarn.lock",
         "**/pnpm-lock.yaml", "**/Dockerfile*", "**/docker-compose*",
         "**/*.lock", "**/Gemfile*", "**/go.mod", "**/go.sum"],
        "runtime_dependency_change",
        0.8,
        "File path matches dependency/infra pattern: {path}",
    ),
]

# --- Patch content heuristics ---
# (regex pattern, category, confidence, reason)

_PATCH_RULES: list[tuple[str, str, float, str]] = [
    # Model/provider references in code or config
    (
        r"(claude|gpt-4|gpt-3\.5|gemini|anthropic|openai|model_name|provider)",
        "model_provider_change",
        0.7,
        "Patch contains model/provider reference",
    ),
    # Budget/cost references
    (
        r"(max_cost|budget|rate_limit|max_tokens|temperature|top_p)",
        "budget_economic_change",
        0.7,
        "Patch contains budget/cost parameter",
    ),
    # System prompt content
    (
        r"(system_prompt|system_instruction|you are a|your role is)",
        "prompt_change",
        0.7,
        "Patch contains system prompt content",
    ),
    # Tool definition patterns
    (
        r"(function_call|tool_choice|tools\s*=|tool_definitions|input_schema)",
        "tool_schema_change",
        0.7,
        "Patch contains tool definition pattern",
    ),
    # Memory/context patterns
    (
        r"(memory_type|context_window|max_context|conversation_history|session_state)",
        "memory_state_change",
        0.65,
        "Patch contains memory/context pattern",
    ),
]


def classify_files(
    files: list[dict[str, Any]],
) -> list[FileClassification]:
    """Classify a list of changed files into agent-relevant categories.

    Args:
        files: List of dicts with at least "file_path" and optionally
               "change_type" and "patch_preview" keys.

    Returns:
        List of FileClassification with deterministic, explainable categories.
    """
    results: list[FileClassification] = []

    for file_info in files:
        file_path = file_info.get("file_path", file_info.get("filename", ""))
        change_type = file_info.get("change_type", file_info.get("status", "modified"))
        patch = file_info.get("patch_preview", file_info.get("patch", ""))

        categories: list[dict[str, Any]] = []
        seen_categories: set[str] = set()

        # Phase 1: Path-based classification
        for patterns, category, confidence, reason_template in _PATH_RULES:
            for pattern in patterns:
                if _path_matches(file_path, pattern):
                    if category not in seen_categories:
                        categories.append({
                            "category": category,
                            "confidence": confidence,
                            "reason": reason_template.format(path=file_path),
                        })
                        seen_categories.add(category)
                    break

        # Phase 2: Patch content heuristics (only if patch is available)
        if patch:
            patch_lower = patch.lower()
            for regex, category, confidence, reason in _PATCH_RULES:
                if category not in seen_categories:
                    if re.search(regex, patch_lower):
                        categories.append({
                            "category": category,
                            "confidence": confidence,
                            "reason": reason,
                        })
                        seen_categories.add(category)

        # If nothing matched, mark as unknown
        if not categories:
            categories.append({
                "category": "unknown",
                "confidence": 0.5,
                "reason": f"No classification rules matched for: {file_path}",
            })

        results.append(FileClassification(
            file_path=file_path,
            change_type=change_type,
            categories=categories,
        ))

    return results


def summarize_classifications(
    classifications: list[FileClassification],
) -> dict[str, Any]:
    """Summarize file classifications into a ChangeSet-level summary.

    Returns a dict with category counts, top categories, and confidence stats.
    """
    category_counts: dict[str, int] = {}
    category_confidences: dict[str, list[float]] = {}

    for fc in classifications:
        for cat in fc.categories:
            name = cat["category"]
            category_counts[name] = category_counts.get(name, 0) + 1
            category_confidences.setdefault(name, []).append(cat["confidence"])

    top_categories = sorted(
        category_counts.items(),
        key=lambda x: x[1],
        reverse=True,
    )

    return {
        "total_files": len(classifications),
        "category_counts": category_counts,
        "top_categories": [c[0] for c in top_categories[:5]],
        "has_unknown": "unknown" in category_counts,
        "avg_confidence": (
            sum(
                sum(confs) / len(confs)
                for confs in category_confidences.values()
            )
            / len(category_confidences)
            if category_confidences
            else 0.0
        ),
    }


    # _path_matches is imported from glob_matcher.py (shared with agent_mapper)
