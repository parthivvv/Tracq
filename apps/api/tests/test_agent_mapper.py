"""Agent mapper tests — resolves affected agents via bindings."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from app.services.change_intelligence.agent_mapper import (
    get_affected_agent_ids,
    get_binding_match_details,
    map_files_to_agents,
)
from app.services.change_intelligence.diff_classifier import FileClassification


@dataclass
class MockBinding:
    """Lightweight mock of AgentRepoBinding for testing without DB."""

    id: UUID = field(default_factory=uuid4)
    org_id: UUID = field(default_factory=uuid4)
    agent_id: UUID = field(default_factory=uuid4)
    installation_id: UUID = field(default_factory=uuid4)
    repo_full_name: str = "org/repo"
    default_branch: str = "main"
    prompt_paths: list[str] = field(default_factory=list)
    tool_schema_paths: list[str] = field(default_factory=list)
    contract_paths: list[str] = field(default_factory=list)
    config_paths: list[str] = field(default_factory=list)
    code_paths: list[str] = field(default_factory=list)
    active: bool = True


def _make_fc(file_path: str) -> FileClassification:
    return FileClassification(file_path=file_path, change_type="modified")


def test_map_files_to_agents_via_bindings():
    """Files matching a binding's path globs return correct agent."""
    binding = MockBinding(prompt_paths=["prompts/*"])
    classifications = [_make_fc("prompts/system.txt")]

    result = map_files_to_agents(classifications, [binding])
    assert "prompts/system.txt" in result
    assert str(binding.agent_id) in result["prompts/system.txt"]


def test_no_binding_returns_empty():
    """Repo with no bindings returns no affected agents."""
    classifications = [_make_fc("src/main.py")]
    result = map_files_to_agents(classifications, [])
    assert result["src/main.py"] == []


def test_multiple_agents_affected():
    """Files matching different bindings return multiple agents."""
    binding1 = MockBinding(prompt_paths=["prompts/*"])
    binding2 = MockBinding(tool_schema_paths=["prompts/*"])

    classifications = [_make_fc("prompts/system.txt")]
    result = get_affected_agent_ids(classifications, [binding1, binding2])
    assert len(result) == 2  # Two different agents


def test_code_paths_match():
    """Code path globs match source files."""
    binding = MockBinding(code_paths=["src/**/*.py"])
    classifications = [_make_fc("src/agent/handler.py")]

    result = map_files_to_agents(classifications, [binding])
    assert str(binding.agent_id) in result["src/agent/handler.py"]


def test_contract_paths_match():
    """Contract path globs match contract files."""
    binding = MockBinding(contract_paths=["*.yaml"])
    classifications = [_make_fc("agent.yaml")]

    result = map_files_to_agents(classifications, [binding])
    assert str(binding.agent_id) in result["agent.yaml"]


def test_unmatched_file_returns_empty_agents():
    """File not matching any binding returns empty agent list."""
    binding = MockBinding(prompt_paths=["prompts/*"])
    classifications = [_make_fc("docs/README.md")]

    result = map_files_to_agents(classifications, [binding])
    assert result["docs/README.md"] == []


def test_get_binding_match_details():
    """Match details include agent_id, category, pattern, and file_path."""
    binding = MockBinding(prompt_paths=["prompts/*.txt"])
    detail = get_binding_match_details("prompts/system.txt", binding)

    assert detail is not None
    assert detail["category"] == "prompt_paths"
    assert detail["pattern"] == "prompts/*.txt"
    assert detail["file_path"] == "prompts/system.txt"


def test_get_binding_match_details_no_match():
    """No match returns None."""
    binding = MockBinding(prompt_paths=["prompts/*"])
    detail = get_binding_match_details("src/main.py", binding)
    assert detail is None


def test_get_affected_agent_ids_deduplicates():
    """Affected agent IDs are deduplicated and sorted."""
    binding = MockBinding(
        prompt_paths=["prompts/*"],
        config_paths=["prompts/*"],
    )
    classifications = [_make_fc("prompts/a.txt"), _make_fc("prompts/b.txt")]

    result = get_affected_agent_ids(classifications, [binding])
    assert len(result) == 1  # Same agent, deduplicated
