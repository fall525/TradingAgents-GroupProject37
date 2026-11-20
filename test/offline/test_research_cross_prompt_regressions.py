"""Reviewed Step 5 regressions: cross prompts, summaries, and opening ordering.

Three defects to pin (tests written first, expected red):

1. Cross-turn prompts must include only the excerpts linked by each claim's
   ``evidence_ids`` — not the whole shared brief and not unrelated excerpts.
2. "Your accepted claims" and "Newly accepted opposing claims" must contain
   accepted claims only; unresolved claims must not be mislabeled as accepted.
3. Opening and ``research_enabled=False`` prompts must retain the pre-Step-5
   history/current_response ordering and behavior.

These tests exercise the real helpers and the real Bull/Bear nodes.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from tradingagents.agents.research_support.research_state import (
    newly_accepted_opposing_claims,
    render_cross_turn_prompt,
    summary_of_accepted_claims,
)
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.dataflows.config import run_config

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": (
        "MARKET-EXCERPT-SENTINEL the close was strong. (2026-01-05) Trend held."
    ),
    "sentiment_report": "SENTIMENT-EXCERPT-SENTINEL retail cooled. (2026-01-07) Mixed.",
    "news_report": "NEWS-EXCERPT-SENTINEL the Fed held rates steady.",
    "fundamentals_report": "FUND-EXCERPT-SENTINEL revenue beat guidance.",
}


def _quality():
    return {
        analyst: {
            "schema_version": "1.0",
            "analyst": analyst,
            "symbol": "NVDA",
            "trade_date": TRADE_DATE,
            "report_md": REPORTS[f"{analyst}_report"],
            "status": "ok",
            "findings": [],
            "coverage": {},
        }
        for analyst in ("market", "sentiment", "news", "fundamentals")
    }


def _base_state():
    return {
        "messages": [HumanMessage(content="NVDA")],
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **REPORTS,
        "analyst_quality": _quality(),
        "investment_debate_state": {
            "history": "",
            "bull_history": "",
            "bear_history": "",
            "current_response": "",
            "count": 0,
        },
    }


def _market_ref():
    from tradingagents.agents.research_support.research_state import build_evidence_refs

    refs = build_evidence_refs(
        {k: REPORTS[k] for k in REPORTS}, _quality(), TRADE_DATE, symbol="NVDA"
    )
    return next(r for r in refs if r["report"] == "market_report")


def _sentiment_ref():
    from tradingagents.agents.research_support.research_state import build_evidence_refs

    refs = build_evidence_refs(
        {k: REPORTS[k] for k in REPORTS}, _quality(), TRADE_DATE, symbol="NVDA"
    )
    return next(r for r in refs if r["report"] == "sentiment_report")


def _claim(cid, text, evidence_ids, priority="high"):
    return {
        "id": cid, "text": text, "kind": "fact", "priority": priority,
        "evidence_ids": list(evidence_ids), "supporting_only": False,
        "fact_check": {"verdict": "report_consistent"},
    }


def _snapshot_with_claims():
    market = _market_ref()
    sentiment = _sentiment_ref()
    return {
        "schema_version": "1",
        "snapshot_id": "x" * 64,
        "shared_brief": {
            "ticker": "NVDA", "trade_date": TRADE_DATE,
            "evidence_refs": [market, sentiment],
        },
        "evidence_refs": [market, sentiment],
        "openings": [{"analyst": "bull", "phase": "opening"},
                     {"analyst": "bear", "phase": "opening"}],
        "claim_records": [
            {"analyst": "bull",
             "accepted": [_claim("bull-claim-00", "Bull accepted", [market["id"]])],
             "unresolved": [_claim("bull-claim-01", "BULL_UNRESOLVED_SENTINEL", [sentiment["id"]])],
             "duplicates": [], "discussion": [], "rejected": []},
            {"analyst": "bear",
             "accepted": [_claim("bear-claim-00", "Bear accepted", [sentiment["id"]])],
             "unresolved": [_claim("bear-claim-01", "BEAR_UNRESOLVED_SENTINEL", [market["id"]])],
             "duplicates": [], "discussion": [], "rejected": []},
        ],
        "expected_actor": "bull",
        "cross_rounds": 0,
        "max_cross_rounds": 2,
        "assignments": {1: {"bull": ["bear-claim-00"], "bear": ["bull-claim-00"]}},
        "assignment_responses": [],
        "pending_claims": [],
    }


# --- Issue 1: only linked excerpts, not the whole brief or unrelated ones ----


@pytest.mark.unit
def test_cross_prompt_has_only_linked_excerpts_not_whole_brief():
    """The cross prompt must not dump the whole shared brief block."""
    snap = _snapshot_with_claims()
    prompt = render_cross_turn_prompt(snap, "bull", 1)
    # It must not contain the whole-brief header/listing.
    assert "Shared research brief" not in prompt, "whole shared brief leaked into cross prompt"
    # The linked market excerpt is present AND shown beside its evidence id
    # (bull-claim-00 cites it).
    market = _market_ref()
    assert market["excerpt"].strip() in prompt
    assert f"excerpt id={market['id']} ->" in prompt, "excerpt must show its evidence id"


@pytest.mark.unit
def test_cross_prompt_excludes_unrelated_excerpts():
    """An excerpt not cited by any item in the prompt must be absent."""
    # Only a market claim/assignment exists; the sentiment excerpt is unrelated.
    market = _market_ref()
    sentiment = _sentiment_ref()
    snap = {
        "schema_version": "1", "snapshot_id": "x" * 64,
        "shared_brief": {"ticker": "NVDA", "trade_date": TRADE_DATE,
                         "evidence_refs": [market, sentiment]},
        "evidence_refs": [market, sentiment],
        "openings": [{"analyst": "bull", "phase": "opening"},
                     {"analyst": "bear", "phase": "opening"}],
        "claim_records": [
            {"analyst": "bull",
             "accepted": [_claim("bull-claim-00", "Bull accepted", [market["id"]])],
             "unresolved": [], "duplicates": [], "discussion": [], "rejected": []},
            {"analyst": "bear",
             "accepted": [_claim("bear-claim-00", "Bear accepted", [market["id"]])],
             "unresolved": [], "duplicates": [], "discussion": [], "rejected": []},
        ],
        "expected_actor": "bull", "cross_rounds": 0, "max_cross_rounds": 2,
        "assignments": {1: {"bull": ["bear-claim-00"], "bear": ["bull-claim-00"]}},
        "assignment_responses": [], "pending_claims": [],
    }
    prompt = render_cross_turn_prompt(snap, "bull", 1)
    assert market["excerpt"].strip() in prompt
    assert sentiment["excerpt"].strip() not in prompt, "unrelated excerpt leaked"


# --- Issue 2: summaries contain accepted claims only ------------------------


@pytest.mark.unit
def test_own_summary_excludes_unresolved_claims():
    snap = _snapshot_with_claims()
    summary = summary_of_accepted_claims(snap, "bull")
    assert "Bull accepted" in summary
    assert "BULL_UNRESOLVED_SENTINEL" not in summary, "unresolved claim mislabeled as accepted"


@pytest.mark.unit
def test_newly_accepted_opposing_excludes_unresolved_claims():
    snap = _snapshot_with_claims()
    summary = newly_accepted_opposing_claims(snap, "bull")
    assert "Bear accepted" in summary
    assert "BEAR_UNRESOLVED_SENTINEL" not in summary, "unresolved opposing claim mislabeled"


# --- Issue 3: opening / disabled prompt ordering is pre-Step-5 --------------


def _capture_prompt(node_factory, state):
    captured = []
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("text only")

    def _invoke(prompt):
        captured.append(prompt)
        # A valid claims envelope so the enhanced path does not error.
        return AIMessage(content=json.dumps({"claims": []}))

    llm.invoke.side_effect = _invoke
    node_factory(llm)(state)
    return captured[0]


@pytest.mark.unit
def test_enhanced_opening_keeps_history_before_closing_instruction():
    """The opening prompt places history/current_response before the closing line."""
    state = _base_state()
    state["investment_debate_state"].update(
        history="PRIOR_HISTORY_SENTINEL", current_response="PRIOR_CURRENT_SENTINEL",
        count=0,
    )
    with run_config({"research_enabled": True}):
        prompt = _capture_prompt(create_bull_researcher, state)
    history_at = prompt.find("PRIOR_HISTORY_SENTINEL")
    current_at = prompt.find("PRIOR_CURRENT_SENTINEL")
    closing_at = prompt.find("Use this information to deliver a compelling bull argument")
    assert history_at != -1 and current_at != -1, "history/current must be present"
    # Pre-Step-5: history/current appear BEFORE the closing instruction line.
    assert history_at < closing_at and current_at < closing_at, (
        "history/current_response must precede the closing instruction (pre-Step-5 order)"
    )


@pytest.mark.unit
def test_disabled_prompt_keeps_history_and_omits_quality_and_brief():
    state = _base_state()
    state["investment_debate_state"].update(
        history="PRIOR_HISTORY_SENTINEL", current_response="PRIOR_CURRENT_SENTINEL",
        count=0,
    )
    with run_config({"research_enabled": False}):
        prompt = _capture_prompt(create_bull_researcher, state)
    history_at = prompt.find("PRIOR_HISTORY_SENTINEL")
    closing_at = prompt.find("Use this information to deliver a compelling bull argument")
    assert history_at != -1 and history_at < closing_at
    assert "Shared research brief" not in prompt
