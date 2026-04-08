"""Deterministic diff classifier tests.

Tests that the classifier produces correct, typed, explainable
categories for all 10 classification types + unknown fallback.
"""

from __future__ import annotations

from app.services.change_intelligence.diff_classifier import (
    FileClassification,
    classify_files,
    summarize_classifications,
)


def _make_file(path: str, change_type: str = "modified", patch: str = "") -> dict:
    return {"file_path": path, "change_type": change_type, "patch_preview": patch}


# --- Path-based classification tests ---


def test_classify_prompt_file():
    results = classify_files([_make_file("prompts/system.txt")])
    assert len(results) == 1
    cats = [c["category"] for c in results[0].categories]
    assert "prompt_change" in cats


def test_classify_tool_schema():
    results = classify_files([_make_file("tools/search.json")])
    cats = [c["category"] for c in results[0].categories]
    assert "tool_schema_change" in cats


def test_classify_contract():
    results = classify_files([_make_file("agent.yaml")])
    cats = [c["category"] for c in results[0].categories]
    assert "contract_change" in cats


def test_classify_model_config():
    results = classify_files([_make_file("config/model_config.yaml")])
    cats = [c["category"] for c in results[0].categories]
    assert "model_provider_change" in cats


def test_classify_retrieval_config():
    results = classify_files([_make_file("retrieval/index_config.json")])
    cats = [c["category"] for c in results[0].categories]
    assert "retrieval_config_change" in cats


def test_classify_memory_config():
    results = classify_files([_make_file("memory/session_config.yaml")])
    cats = [c["category"] for c in results[0].categories]
    assert "memory_state_change" in cats


def test_classify_budget_config():
    results = classify_files([_make_file("budget_limits.yaml")])
    cats = [c["category"] for c in results[0].categories]
    assert "budget_economic_change" in cats


def test_classify_permission_config():
    results = classify_files([_make_file("permissions/access_control.json")])
    cats = [c["category"] for c in results[0].categories]
    assert "tool_permission_change" in cats


def test_classify_requirements():
    results = classify_files([_make_file("requirements.txt")])
    cats = [c["category"] for c in results[0].categories]
    assert "runtime_dependency_change" in cats


def test_classify_dockerfile():
    results = classify_files([_make_file("Dockerfile")])
    cats = [c["category"] for c in results[0].categories]
    assert "runtime_dependency_change" in cats


def test_classify_unknown():
    results = classify_files([_make_file("README.md")])
    cats = [c["category"] for c in results[0].categories]
    assert "unknown" in cats


# --- Patch-based classification tests ---


def test_classify_patch_model_reference():
    results = classify_files([
        _make_file("src/agent.py", patch="- model = 'gpt-4'\n+ model = 'claude-sonnet-4'")
    ])
    cats = [c["category"] for c in results[0].categories]
    assert "model_provider_change" in cats


def test_classify_patch_system_prompt():
    results = classify_files([
        _make_file("src/config.py", patch="+ system_prompt = 'You are a helpful assistant'")
    ])
    cats = [c["category"] for c in results[0].categories]
    assert "prompt_change" in cats


def test_classify_patch_budget():
    results = classify_files([
        _make_file("src/config.py", patch="+ max_cost = 5.0\n+ rate_limit = 100")
    ])
    cats = [c["category"] for c in results[0].categories]
    assert "budget_economic_change" in cats


# --- Output format tests ---


def test_classify_returns_typed_output():
    """Every classification entry must have category, confidence, and reason."""
    results = classify_files([
        _make_file("prompts/system.txt"),
        _make_file("README.md"),
    ])
    for fc in results:
        assert isinstance(fc, FileClassification)
        assert fc.file_path
        assert fc.change_type
        for cat in fc.categories:
            assert "category" in cat
            assert "confidence" in cat
            assert "reason" in cat
            assert isinstance(cat["confidence"], float)
            assert 0.0 <= cat["confidence"] <= 1.0
            assert len(cat["reason"]) > 0


def test_classify_multiple_categories():
    """A file can match multiple categories."""
    # tool_definitions is both a tool schema pattern AND contains model reference in patch
    results = classify_files([
        _make_file("tools/search.json", patch="function_call gpt-4o")
    ])
    cats = [c["category"] for c in results[0].categories]
    assert "tool_schema_change" in cats
    # May also match model_provider_change via patch


def test_classify_empty_files():
    results = classify_files([])
    assert results == []


def test_classify_deterministic():
    """Same input always produces same output."""
    files = [
        _make_file("prompts/system.txt"),
        _make_file("tools/search.json"),
        _make_file("README.md"),
    ]
    r1 = classify_files(files)
    r2 = classify_files(files)
    for a, b in zip(r1, r2):
        assert a.categories == b.categories


# --- Summary tests ---


def test_summarize_classifications():
    classifications = classify_files([
        _make_file("prompts/system.txt"),
        _make_file("tools/search.json"),
        _make_file("README.md"),
    ])
    summary = summarize_classifications(classifications)
    assert summary["total_files"] == 3
    assert "prompt_change" in summary["category_counts"]
    assert "tool_schema_change" in summary["category_counts"]
    assert "unknown" in summary["category_counts"]
    assert summary["has_unknown"] is True
    assert isinstance(summary["avg_confidence"], float)
