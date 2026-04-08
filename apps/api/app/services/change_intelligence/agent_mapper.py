"""Agent mapper — resolves which agents are affected by changed files.

Uses AgentRepoBinding path globs to match changed file paths to agents.
Requires installation-scoped binding lookup (org_id + installation_id + repo).
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.models.github_installation import AgentRepoBinding
from app.services.change_intelligence.diff_classifier import FileClassification
from app.services.change_intelligence.glob_matcher import path_matches

logger = logging.getLogger("tracq.change_intelligence.mapper")


def map_files_to_agents(
    classifications: list[FileClassification],
    bindings: list[AgentRepoBinding],
) -> dict[str, list[str]]:
    """Map classified files to affected agent IDs via repo bindings.

    Args:
        classifications: Classified files from the diff classifier.
        bindings: Active AgentRepoBindings for this repo + installation.

    Returns:
        Dict mapping file_path → list of affected agent_id strings.
    """
    file_to_agents: dict[str, list[str]] = {}

    for fc in classifications:
        matched_agents: set[str] = set()

        for binding in bindings:
            if _file_matches_binding(fc.file_path, binding):
                matched_agents.add(str(binding.agent_id))

        file_to_agents[fc.file_path] = sorted(matched_agents)

    return file_to_agents


def get_affected_agent_ids(
    classifications: list[FileClassification],
    bindings: list[AgentRepoBinding],
) -> list[str]:
    """Get the deduplicated set of all affected agent IDs.

    Returns sorted list of unique agent ID strings.
    """
    agent_ids: set[str] = set()
    file_map = map_files_to_agents(classifications, bindings)

    for agents in file_map.values():
        agent_ids.update(agents)

    return sorted(agent_ids)


def _file_matches_binding(file_path: str, binding: AgentRepoBinding) -> bool:
    """Check if a file path matches any of a binding's path globs.

    Checks all path categories: prompt, tool_schema, contract, config, code.
    """
    all_patterns: list[str] = [
        *binding.prompt_paths,
        *binding.tool_schema_paths,
        *binding.contract_paths,
        *binding.config_paths,
        *binding.code_paths,
    ]

    for pattern in all_patterns:
        if path_matches(file_path, pattern):
            return True

    return False


def get_binding_match_details(
    file_path: str,
    binding: AgentRepoBinding,
) -> dict[str, Any] | None:
    """Get detailed match info for a file against a binding.

    Returns which path category and pattern matched, or None if no match.
    """
    path_categories = {
        "prompt_paths": binding.prompt_paths,
        "tool_schema_paths": binding.tool_schema_paths,
        "contract_paths": binding.contract_paths,
        "config_paths": binding.config_paths,
        "code_paths": binding.code_paths,
    }

    for category, patterns in path_categories.items():
        for pattern in patterns:
            if not path_matches(file_path, pattern):
                continue
            return {
                    "agent_id": str(binding.agent_id),
                    "category": category,
                    "pattern": pattern,
                    "file_path": file_path,
                }

    return None
