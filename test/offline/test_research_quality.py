"""Bull and Bear consume Stage 1 quality through one shared evaluator (enhanced mode).

In enhanced mode (``research_enabled`` true, default false) the two researchers
read ``state["analyst_quality"]`` read-only through a single shared evaluator and
assemble the analyst report material from it:

- a report-level ``error`` finding (including D-2/D-4) excludes the report from
  directional evidence even when ``status`` is ``ok``;
- a ``missing`` or empty report is excluded;
- a ``partial`` report is supporting context only, carrying its source/coverage
  limits and an explicit note that it cannot support a direction on its own;
- absent/unreadable quality metadata is ``unknown`` and the report is labelled
  unverified.

The captured prompts must not contain the text of an excluded report, for both
the Bull and the Bear researcher. These tests exercise the prompt as actually
sent (fake LLM records it), offline, with no network.

Requirements referenced: REQ-FR-004 (D-4 severity), REQ-INV-005 (read-only
keys), REQ-INV-007 (missing is not healthy), REQ-FR-010 (disabled is inert).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.dataflows.config import run_config

# Distinct, searchable sentinels so absence from a prompt is unambiguous.
MARKET_TEXT = "MARKET-SENTINEL-ok-momentum-constructive"
SENTIMENT_TEXT = "SENTIMENT-SENTINEL-partial-retail-mixed"
NEWS_TEXT = "NEWS-SENTINEL-ok-headline-steady-capex"
FUND_TEXT = "FUNDAMENTALS-SENTINEL-error-should-be-excluded"
MISSING_TEXT = "MISSING-SENTINEL-report-should-be-excluded"


def _state(quality, overrides=None):
    reports = {
        "market_report": MARKET_TEXT,
        "sentiment_report": SENTIMENT_TEXT,
        "news_report": NEWS_TEXT,
        "fundamentals_report": FUND_TEXT,
    }
    if overrides:
        reports.update(overrides)
    return {
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": "2026-01-09",
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **reports,
        "analyst_quality": quality,
        "investment_debate_state": {
            "history": "",
            "bull_history": "",
            "bear_history": "",
            "current_response": "",
            "count": 0,
        },
    }


def _envelope(analyst, status, findings=None, report_md=None):
    return {
        "schema_version": "1.0",
        "analyst": analyst,
        "symbol": "NVDA",
        "trade_date": "2026-01-09",
        "status": status,
        "report_md": report_md if report_md is not None else "",
        "claims": {},
        "coverage": {},
        "provenance": [],
        "findings": findings or [],
        "metrics": {},
        "generated_at": "2026-01-09T00:00:00+00:00",
    }


def _all_ok_quality():
    return {
        "market": _envelope("market", "ok"),
        "sentiment": _envelope("sentiment", "ok"),
        "news": _envelope("news", "ok"),
        "fundamentals": _envelope("fundamentals", "ok"),
    }


def _capture_prompt(node, state):
    captured = {}

    def _record(prompt):
        captured["prompt"] = prompt
        return MagicMock(content="argument")

    llm = MagicMock()
    llm.invoke.side_effect = _record
    node(llm)(state)
    return captured["prompt"]


def _bull_prompt(state):
    return _capture_prompt(create_bull_researcher, state)


def _bear_prompt(state):
    return _capture_prompt(create_bear_researcher, state)


def _both_prompts(state):
    return {"bull": _bull_prompt(state), "bear": _bear_prompt(state)}


# --- 1. ok reports are evidence --------------------------------------------


@pytest.mark.unit
def test_ok_reports_are_evidence():
    """Clean envelopes: every report's text is supplied to both researchers."""
    state = _state(_all_ok_quality())
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for name, prompt in prompts.items():
        for text in (MARKET_TEXT, SENTIMENT_TEXT, NEWS_TEXT, FUND_TEXT):
            assert text in prompt, f"{name} prompt missing {text}"


# --- 2. partial report is supporting context -------------------------------


@pytest.mark.unit
def test_partial_report_is_supporting_context():
    """A partial report is present, flagged as supporting-only with its limits."""
    quality = _all_ok_quality()
    quality["sentiment"] = _envelope("sentiment", "partial")
    quality["sentiment"]["coverage"] = {
        "sources": {"reddit": "unavailable_placeholder", "stocktwits": "ok"}
    }
    state = _state(quality)
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for name, prompt in prompts.items():
        assert SENTIMENT_TEXT in prompt, f"{name} prompt dropped partial report"
        low = prompt.lower()
        assert "cannot support a direction on its own" in low, f"{name}: no partial caveat"
        assert "reddit" in low, f"{name}: missing source/coverage limits"


# --- 3. missing report / empty ok report are excluded ----------------------


@pytest.mark.unit
def test_missing_report_is_excluded():
    """A missing (or empty ok) report is not supplied to either researcher."""
    quality = _all_ok_quality()
    quality["fundamentals"] = _envelope("fundamentals", "missing")
    state = _state(quality, overrides={"fundamentals_report": MISSING_TEXT})
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for name, prompt in prompts.items():
        assert MISSING_TEXT not in prompt, f"{name} prompt leaked missing report text"


@pytest.mark.unit
def test_empty_ok_report_is_excluded():
    """An ok envelope whose report text is empty carries no text into evidence."""
    quality = _all_ok_quality()
    state = _state(quality, overrides={"news_report": ""})
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for prompt in prompts.values():
        assert NEWS_TEXT not in prompt


# --- 4. absent quality metadata is unverified ------------------------------


@pytest.mark.unit
def test_absent_quality_is_unverified():
    """No analyst_quality key: reports are labelled unverified, not evidence."""
    state = _state({})
    state.pop("analyst_quality")
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for name, prompt in prompts.items():
        assert "unverified" in prompt.lower(), f"{name}: no unverified label"
        # Unverified is not directional evidence.
        assert "market-report evidence" not in prompt.lower()


# --- 5. ok status with a D-4 error is excluded -----------------------------


@pytest.mark.unit
def test_ok_with_d4_error_is_excluded():
    """A report-level error finding excludes the report even when status is ok."""
    quality = _all_ok_quality()
    quality["fundamentals"] = _envelope(
        "fundamentals",
        "ok",
        findings=[
            {
                "id": "D-4",
                "severity": "error",
                "message": "Reported price does not match the verified snapshot.",
                "evidence": "980.0",
            }
        ],
    )
    state = _state(quality)
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for name, prompt in prompts.items():
        assert FUND_TEXT not in prompt, f"{name} prompt leaked excluded report text"


@pytest.mark.unit
def test_ok_with_d2_error_is_excluded():
    """D-2 carried as severity=error also excludes the report despite status ok."""
    quality = _all_ok_quality()
    quality["news"] = _envelope(
        "news",
        "ok",
        findings=[
            {
                "id": "D-2",
                "severity": "error",
                "message": "Failed dimension was not declared.",
                "evidence": "get_news",
            }
        ],
    )
    state = _state(quality)
    with run_config({"research_enabled": True}):
        prompts = _both_prompts(state)
    for prompt in prompts.values():
        assert NEWS_TEXT not in prompt, "prompt leaked excluded report text"


# --- 6. disabled mode leaves the prompt unchanged --------------------------


@pytest.mark.unit
def test_disabled_mode_prompt_unchanged():
    """With research_enabled unset, quality is ignored even when it carries an error.

    An error-bearing envelope would exclude the report in enhanced mode; disabled
    mode must not consult quality at all, so the report text stays in the prompt.
    """
    quality = _all_ok_quality()
    quality["fundamentals"] = _envelope(
        "fundamentals",
        "ok",
        findings=[
            {
                "id": "D-4",
                "severity": "error",
                "message": "Reported price does not match the verified snapshot.",
                "evidence": "980.0",
            }
        ],
    )
    state = _state(quality)
    with run_config({}):
        prompts = _both_prompts(state)
    for prompt in prompts.values():
        # Baseline format has no quality annotation; report text still present.
        assert FUND_TEXT in prompt
        assert "unverified" not in prompt.lower()


# --- 7. evaluator/side effects are read-only -------------------------------


@pytest.mark.unit
def test_quality_mapping_is_not_mutated():
    """Reading quality to assemble prompts must not mutate the state mapping."""
    import copy

    quality = _all_ok_quality()
    quality["sentiment"] = _envelope("sentiment", "partial")
    state = _state(quality)
    before = copy.deepcopy(state["analyst_quality"])
    with run_config({"research_enabled": True}):
        _both_prompts(state)
    assert state["analyst_quality"] == before
