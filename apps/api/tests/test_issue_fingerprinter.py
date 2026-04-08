"""Tests for the issue fingerprinter — deterministic fingerprinting."""

from __future__ import annotations

from app.services.change_intelligence.issue_fingerprinter import (
    compute_cluster_fingerprint,
    compute_issue_fingerprint,
    compute_issue_severity,
    compute_issue_title,
)


class TestIssueFingerprint:
    def test_same_inputs_same_fingerprint(self):
        fp1 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        fp2 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        assert fp1 == fp2

    def test_different_suites_different_fingerprint(self):
        fp1 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        fp2 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s2"])
        assert fp1 != fp2

    def test_different_categories_different_fingerprint(self):
        fp1 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        fp2 = compute_issue_fingerprint("warn", ["a1"], ["contract_change"], ["s1"])
        assert fp1 != fp2

    def test_ordering_does_not_change_fingerprint(self):
        fp1 = compute_issue_fingerprint("warn", ["a2", "a1"], ["b", "a"], ["s2", "s1"])
        fp2 = compute_issue_fingerprint("warn", ["a1", "a2"], ["a", "b"], ["s1", "s2"])
        assert fp1 == fp2

    def test_fingerprint_is_64_char_hex(self):
        fp = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        assert len(fp) == 64
        assert all(c in "0123456789abcdef" for c in fp)


class TestClusterFingerprint:
    def test_same_inputs_same_fingerprint(self):
        fp1 = compute_cluster_fingerprint(["a1"], ["prompt_change"])
        fp2 = compute_cluster_fingerprint(["a1"], ["prompt_change"])
        assert fp1 == fp2

    def test_broader_than_issue_fingerprint(self):
        """Cluster fp omits failing suites, so different suites cluster together."""
        issue_fp1 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s1"])
        issue_fp2 = compute_issue_fingerprint("warn", ["a1"], ["prompt_change"], ["s2"])
        cluster_fp = compute_cluster_fingerprint(["a1"], ["prompt_change"])
        # Issue fingerprints differ (different suites)
        assert issue_fp1 != issue_fp2
        # But cluster fingerprint is the same for both
        assert cluster_fp == compute_cluster_fingerprint(["a1"], ["prompt_change"])

    def test_ordering_does_not_change_cluster_fingerprint(self):
        fp1 = compute_cluster_fingerprint(["a2", "a1"], ["b", "a"])
        fp2 = compute_cluster_fingerprint(["a1", "a2"], ["a", "b"])
        assert fp1 == fp2


class TestSeverity:
    def test_failed_runs_is_high(self):
        assert compute_issue_severity("warn", ["prompt_change"], 1, 0) == "high"

    def test_error_runs_is_high(self):
        assert compute_issue_severity("warn", ["prompt_change"], 0, 1) == "high"

    def test_manual_review_is_high(self):
        assert compute_issue_severity("manual_review", ["unknown"], 0, 0) == "high"

    def test_error_verdict_is_high(self):
        assert compute_issue_severity("error", [], 0, 0) == "high"

    def test_contract_category_is_high(self):
        assert compute_issue_severity("warn", ["contract_change"], 0, 0) == "high"

    def test_budget_category_is_medium(self):
        assert compute_issue_severity("warn", ["budget_economic_change"], 0, 0) == "medium"

    def test_residual_is_low(self):
        assert compute_issue_severity("warn", ["model_provider_change"], 0, 0) == "low"


class TestTitle:
    def test_failed_runs_title(self):
        title = compute_issue_title("warn", ["prompt_change"], 1, 2)
        assert "2 regression(s)" in title

    def test_manual_review_title(self):
        title = compute_issue_title("manual_review", ["unknown"], 1, 0)
        assert "Manual review" in title

    def test_error_title(self):
        title = compute_issue_title("error", [], 0, 0)
        assert "error" in title.lower()
