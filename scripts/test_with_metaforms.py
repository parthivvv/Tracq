#!/usr/bin/env python3
"""Test Tracq by simulating realistic traces from the Metaforms agent system.

This script reads the actual Metaforms agent structure and sends realistic
traces that mirror what Metaforms' agents do in production.

Prerequisites:
  1. Tracq API running at localhost:8000
  2. Run: bash scripts/seed.sh  (or create an account manually)

Usage:
  API_KEY=tr_xxx python scripts/test_with_metaforms.py
"""

from __future__ import annotations

import os
import sys
import random
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "packages", "sdk-python", "src"))

from tracq import LogRun

API_KEY = os.environ.get("API_KEY", "")
BASE_URL = os.environ.get("TRACQ_URL", "http://localhost:8000")

if not API_KEY:
    print("Usage: API_KEY=tr_xxx python scripts/test_with_metaforms.py")
    print("")
    print("To get an API key:")
    print("  1. Open http://localhost:3000/login")
    print("  2. Login with demo@tracq.dev")
    print("  3. Go to Settings > Create API Key")
    sys.exit(1)

lr = LogRun(api_key=API_KEY, base_url=BASE_URL)

print("=" * 50)
print("  Tracq × Metaforms Integration Test")
print("=" * 50)
print()


# ─── Agent 1: Survey Programming Agent ───────────────────────────

@lr.trace("survey-programming-agent")
def run_survey_programming(project_name: str) -> str:
    """Simulates Metaforms' survey_programming_agent_decipher.py"""

    # Step 1: Load project context
    lr.tool_call(
        "load_project_context",
        input={"project_id": "proj_abc123", "project_name": project_name},
        output={"questionnaire_blocks": 24, "languages": ["en", "es", "fr"]},
    )

    # Step 2: Analyze questionnaire structure
    lr.llm_call(
        "claude-sonnet-4-20250514",
        provider="anthropic",
        prompt_tokens=3200,
        completion_tokens=1800,
        cost_usd=0.027,
    )

    # Step 3: Generate Decipher XML
    lr.tool_call(
        "generate_decipher_xml",
        input={"blocks": 24, "logic_branches": 8},
        output={"xml_size_bytes": 45000, "questions_generated": 24},
        cost_usd=0.003,
    )

    # Step 4: Validate programming
    lr.tool_call(
        "validate_survey_logic",
        input={"xml_path": "/tmp/survey_abc123.xml"},
        output={"errors": 0, "warnings": 2, "valid": True},
    )

    # Step 5: Deploy to test environment
    lr.tool_call(
        "deploy_to_test",
        input={"survey_id": "abc123", "environment": "staging"},
        output={"url": "https://staging.metaforms.ai/s/abc123", "status": "deployed"},
    )

    return "Survey programmed and deployed to staging"


# ─── Agent 2: QA Agent ───────────────────────────────────────────

@lr.trace("qa-agent")
def run_qa_check(survey_id: str) -> str:
    """Simulates Metaforms' qa_agent.py"""

    # Step 1: Load survey for QA
    lr.tool_call(
        "load_survey_for_qa",
        input={"survey_id": survey_id},
        output={"questions": 24, "logic_paths": 12},
    )

    # Step 2: AI analysis of question quality
    lr.llm_call(
        "gpt-4o",
        provider="openai",
        prompt_tokens=4500,
        completion_tokens=2200,
        cost_usd=0.038,
    )

    # Step 3: Check for bias
    lr.tool_call(
        "bias_detection",
        input={"questions": 24},
        output={"biased_questions": 1, "suggestions": 3},
    )

    # Step 4: Readability scoring
    lr.tool_call(
        "readability_score",
        input={"text_blocks": 24},
        output={"avg_grade_level": 8.2, "complex_questions": 3},
    )

    # Step 5: Generate QA report
    lr.llm_call(
        "claude-sonnet-4-20250514",
        provider="anthropic",
        prompt_tokens=2000,
        completion_tokens=1500,
        cost_usd=0.018,
    )

    return "QA complete: 1 bias issue, 3 readability suggestions"


# ─── Agent 3: Report Agent ───────────────────────────────────────

@lr.trace("report-generation-agent")
def generate_report(project_id: str) -> str:
    """Simulates Metaforms' report_agent.py"""

    # Step 1: Load survey data
    lr.tool_call(
        "load_survey_responses",
        input={"project_id": project_id, "response_count": 1500},
        output={"loaded": 1500, "complete_rate": 0.87},
    )

    # Step 2: Statistical analysis
    lr.tool_call(
        "run_cross_tabulation",
        input={"dimensions": ["age", "gender", "region"], "metrics": ["satisfaction", "nps"]},
        output={"tables": 12, "significant_findings": 5},
        cost_usd=0.005,
    )

    # Step 3: AI narrative generation
    lr.llm_call(
        "gpt-4o",
        provider="openai",
        prompt_tokens=8000,
        completion_tokens=4000,
        cost_usd=0.072,
    )

    # Step 4: Chart generation
    lr.tool_call(
        "generate_charts",
        input={"chart_types": ["bar", "pie", "trend"], "count": 8},
        output={"charts_generated": 8, "format": "svg"},
    )

    # Step 5: Export to PDF
    lr.tool_call(
        "export_report_pdf",
        input={"pages": 24, "format": "A4"},
        output={"file_size_mb": 3.2, "path": "/reports/proj_123_final.pdf"},
    )

    return "Report generated: 24 pages, 8 charts, 5 key findings"


# ─── Agent 4: Document Analyzer (failure scenario) ───────────────

@lr.trace("document-analysis-agent")
def analyze_document(doc_path: str) -> str:
    """Simulates document_analyser with a rate limit failure"""

    lr.tool_call(
        "extract_text_ocr",
        input={"path": doc_path, "pages": 15},
        output={"text_length": 25000, "confidence": 0.94},
    )

    # LLM call hits rate limit
    lr.tool_call(
        "classify_document_sections",
        input={"text_length": 25000},
        output={"error": "Rate limited", "retry_after": 30},
        status_code=429,
        error="Too Many Requests",
    )

    lr.llm_call(
        "gpt-4o-mini",
        provider="openai",
        prompt_tokens=12000,
        completion_tokens=0,
        cost_usd=0.0,
    )

    raise RuntimeError("Document analysis failed: LLM rate limited after OCR extraction")


# ─── Agent 5: Translation Agent ──────────────────────────────────

@lr.trace("translation-agent")
def translate_survey(survey_id: str, target_langs: list[str]) -> str:
    """Simulates Metaforms' translation_agent.py"""

    lr.tool_call(
        "load_source_strings",
        input={"survey_id": survey_id},
        output={"string_count": 156, "source_lang": "en"},
    )

    for lang in target_langs:
        lr.llm_call(
            "gpt-4o",
            provider="openai",
            prompt_tokens=3000,
            completion_tokens=2800,
            cost_usd=0.032,
        )
        lr.tool_call(
            "save_translation",
            input={"lang": lang, "strings": 156},
            output={"saved": 156, "quality_score": 0.92},
        )

    lr.tool_call(
        "validate_translations",
        input={"languages": target_langs},
        output={"issues": 2, "all_complete": True},
    )

    return f"Translated to {len(target_langs)} languages with 2 minor issues"


# ─── Run All ─────────────────────────────────────────────────────

if __name__ == "__main__":
    results = []

    print("1. Survey Programming Agent...")
    r = run_survey_programming("Consumer Brand Health Q1 2026")
    print(f"   ✓ {r}")
    results.append(("survey-programming", "ok"))

    print("2. QA Agent...")
    r = run_qa_check("survey_abc123")
    print(f"   ✓ {r}")
    results.append(("qa", "ok"))

    print("3. Report Generation Agent...")
    r = generate_report("proj_brandhealth_2026")
    print(f"   ✓ {r}")
    results.append(("report", "ok"))

    print("4. Document Analyzer (expected failure)...")
    try:
        analyze_document("/uploads/client_brief.pdf")
    except RuntimeError as e:
        print(f"   ✓ Error trace captured: {e}")
        results.append(("doc-analysis", "error"))

    print("5. Translation Agent...")
    r = translate_survey("survey_abc123", ["es", "fr", "de", "ja"])
    print(f"   ✓ {r}")
    results.append(("translation", "ok"))

    lr.close()

    print()
    print("=" * 50)
    print(f"  Sent {len(results)} traces to Tracq")
    print()
    for name, status in results:
        icon = "✓" if status == "ok" else "✗"
        print(f"  {icon} {name}: {status}")
    print()
    print(f"  Open http://localhost:3000/dashboard/traces")
    print(f"  to see all 5 Metaforms agent traces.")
    print()
    print("  Next steps:")
    print("    → Click an agent → 'Infer Contract'")
    print("    → Click a trace → see tool calls + LLM costs")
    print("    → Go to Tests → 'Run Suite' to regression test")
    print("=" * 50)
