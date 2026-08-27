"""AI insight tests: provider abstraction and grounding.

The provider tests need no database. The grounding tests -- the important ones --
run against the warehouse and assert the central guarantee of the feature: every
number in a generated narrative traces back to a computed fact.
"""

from __future__ import annotations

import os
import re

import pytest

from conftest import requires_db

from app.ai.provider import (
    GeminiProvider,
    InsightRequest,
    TemplateProvider,
    get_insight_provider,
    reset_provider_cache,
)


# =========================================================== provider ======


def test_template_provider_produces_prose():
    provider = TemplateProvider()
    request = InsightRequest(
        kind="test", subject="Test",
        facts=["The team won by 5 wickets", "They scored 180 runs"],
        numbers={"margin": 5},
    )
    result = provider.generate(request)
    assert result.provider == "template"
    assert result.text.endswith(".")
    assert "5 wickets" in result.text
    assert "180 runs" in result.text


def test_template_provider_handles_no_facts():
    result = TemplateProvider().generate(
        InsightRequest(kind="test", subject="Empty", facts=[], numbers={})
    )
    assert result.text  # graceful, not blank


def test_template_preserves_proper_nouns():
    """A connective must not lower-case a following proper noun."""
    result = TemplateProvider().generate(
        InsightRequest(
            kind="test", subject="X",
            facts=["Mumbai won the toss", "Chennai chased it down"],
            numbers={},
        )
    )
    assert "Chennai" in result.text
    assert "chennai" not in result.text


def test_provider_selection_without_key():
    reset_provider_cache()
    os.environ.pop("GEMINI_API_KEY", None)
    provider = get_insight_provider()
    assert provider.name == "template"
    reset_provider_cache()


def test_provider_selection_with_key():
    reset_provider_cache()
    os.environ["GEMINI_API_KEY"] = "fake-key"
    try:
        provider = get_insight_provider()
        assert provider.name == "gemini"
    finally:
        os.environ.pop("GEMINI_API_KEY", None)
        reset_provider_cache()


def test_gemini_falls_back_on_failure():
    """A failed Gemini call degrades to template output, never an exception."""
    provider = GeminiProvider(api_key="definitely-invalid", timeout=2.0)
    request = InsightRequest(
        kind="test", subject="Fallback",
        facts=["The match went to a super over"], numbers={},
    )
    result = provider.generate(request)  # will fail to reach Google
    assert result.text  # non-empty
    assert result.provider == "template_fallback"


# =========================================================== grounding =====


@requires_db
def test_match_report_is_grounded(client, sample_match_id):
    """Every integer in the match narrative appears in the supporting facts."""
    if sample_match_id is None:
        pytest.skip("no two-innings match available")
    report = client.get(f"/api/v1/ai/matches/{sample_match_id}/report").json()
    narrative_numbers = set(re.findall(r"\d+", report["narrative"]))
    fact_numbers = set(re.findall(r"\d+", " ".join(report["facts"])))
    ungrounded = narrative_numbers - fact_numbers
    assert not ungrounded, f"ungrounded numbers in narrative: {ungrounded}"


@requires_db
def test_player_scouting_is_grounded(client):
    page = client.get("/api/v1/players?limit=1&sort_by=runs").json()
    pid = page["data"][0]["player_id"]
    scouting = client.get(f"/api/v1/ai/players/{pid}/scouting").json()
    narrative_numbers = set(re.findall(r"\d+", scouting["narrative"]))
    fact_numbers = set(re.findall(r"\d+", " ".join(scouting["facts"])))
    assert not (narrative_numbers - fact_numbers)


@requires_db
def test_ai_status_reports_provider(client):
    status = client.get("/api/v1/ai/status").json()
    assert status["provider"] in {"template", "gemini"}
    assert isinstance(status["ai_enabled"], bool)


@requires_db
def test_ai_match_report_404(client):
    assert client.get("/api/v1/ai/matches/999999/report").status_code == 404
