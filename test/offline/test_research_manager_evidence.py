"""Stage 2 Manager evidence handoff: deterministic evidence block.

The enhanced Research Manager prompt must carry one deterministic, model-free
evidence block built from ``state["research_state"]``:

- accepted original claims (bull and bear);
- recorded agree / oppose / unresolved responses;
- pending high-priority claim ids;
- valid evidence ids;
- the existing Stage 1 quality limitations.

It must exclude rejected claims, malformed / duplicate / unknown responses,
duplicate claim bodies, and any raw model reply text. The block is read-only
(no mutation of ``research_state``), injected once into the real enhanced
Manager prompt without changing the public ``investment_plan`` format, and adds
no model call. Manager disposition / action-direction validation is out of scope.
"""

from __future__ import annotations

import copy
from unittest.mock import MagicMock

import pytest

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.research_support.manager_plan import EnhancedResearchPlan
from tradingagents.agents.research_support.manager_validation import manager_requirements
from tradingagents.agents.research_support.research_state import (
    build_evidence_refs,
    render_manager_evidence_block,
)
from tradingagents.agents.schemas import PortfolioRating
from tradingagents.dataflows.config import run_config
from tradingagents.guardrails import render_quality_summary

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": "MARKET-EXCERPT-SENTINEL the close was strong. (2026-01-05) Trend held.",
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


def _partial_quality():
    """Market ok, sentiment partial, news ok, fundamentals ok with a D-4 error."""
    quality = _quality()
    quality["sentiment"] = {**quality["sentiment"], "status": "partial"}
    quality["fundamentals"] = {
        **quality["fundamentals"],
        "findings": [
            {"id": "D-4", "severity": "error", "message": "uncalled indicator",
             "evidence": ""},
        ],
    }
    return quality


def _refs():
    return build_evidence_refs(
        {k: REPORTS[k] for k in REPORTS}, _quality(), TRADE_DATE, symbol="NVDA"
    )


def _market_ref():
    return next(r for r in _refs() if r["report"] == "market_report")


def _sentiment_ref():
    return next(r for r in _refs() if r["report"] == "sentiment_report")


def _claim(cid, text, evidence_ids, priority="high"):
    return {
        "id": cid, "text": text, "kind": "fact", "priority": priority,
        "stance": "bullish", "evidence_ids": list(evidence_ids),
        "supporting_only": False, "fact_check": {"verdict": "report_consistent"},
    }


def _research_state():
    market = _market_ref()
    sentiment = _sentiment_ref()
    return {
        "schema_version": "1",
        "snapshot_id": "x" * 64,
        "shared_brief": {"ticker": "NVDA", "trade_date": TRADE_DATE,
                         "evidence_refs": [market, sentiment]},
        "evidence_refs": [market, sentiment],
        "openings": [{"analyst": "bull", "phase": "opening"},
                     {"analyst": "bear", "phase": "opening"}],
        "claim_records": [
            {
                "analyst": "bull",
                "accepted": [
                    _claim("bull-claim-00", "BULL_ACCEPTED_SENTINEL", [market["id"]]),
                ],
                "unresolved": [
                    _claim("bull-claim-01", "BULL_UNRESOLVED_SENTINEL", [sentiment["id"]]),
                ],
                "duplicates": [
                    {**_claim("bull-claim-02", "BULL_DUPLICATE_BODY_SENTINEL",
                              [market["id"]]), "duplicate_of": "bull-claim-00"},
                ],
                "discussion": [],
                "rejected": [
                    {"index": 0, "reason": "fact_conflict",
                     "claim_id": "bull-claim-09", "text": "BULL_REJECTED_SENTINEL"},
                ],
                "original_reply": "BULL_RAW_REPLY_SENTINEL full model reply",
            },
            {
                "analyst": "bear",
                "accepted": [
                    _claim("bear-claim-00", "BEAR_ACCEPTED_SENTINEL", [sentiment["id"]]),
                ],
                "unresolved": [],
                "duplicates": [],
                "discussion": [],
                "rejected": [],
                "original_reply": "BEAR_RAW_REPLY_SENTINEL full model reply",
            },
        ],
        "expected_actor": "bull",
        "cross_rounds": 0,
        "max_cross_rounds": 2,
        "assignments": {1: {"bull": ["bear-claim-00"], "bear": ["bull-claim-00"]}},
        "assignment_responses": [
            {
                "round": 1, "analyst": "bull", "assigned": ["bear-claim-00"],
                "responses": [{"target": "bear-claim-00", "stance": "oppose"}],
                "missing": [], "duplicate": [], "invalid": [], "unknown": [],
            },
            {
                "round": 1, "analyst": "bear", "assigned": ["bull-claim-00"],
                "responses": [{"target": "bull-claim-00", "stance": "agree"}],
                "missing": [], "duplicate": [], "invalid": [], "unknown": [],
            },
        ],
        "pending_claims": [],
    }


# --- Renderer: positive content -------------------------------------------


@pytest.mark.unit
def test_block_includes_accepted_claims_from_both_sides():
    block = render_manager_evidence_block(_research_state())
    assert "BULL_ACCEPTED_SENTINEL" in block
    assert "BEAR_ACCEPTED_SENTINEL" in block


@pytest.mark.unit
def test_block_lists_recorded_agree_oppose_unresolved():
    block = render_manager_evidence_block(_research_state())
    low = block.lower()
    # The recorded responses themselves are rendered with their stance.
    assert "bear-claim-00" in block and "oppose" in low
    assert "bull-claim-00" in block and "agree" in low
    # The unresolved stance value is represented in the responses section.
    assert "unresolved" in low


@pytest.mark.unit
def test_block_includes_pending_high_priority_ids():
    state = _research_state()
    # An accepted high-priority claim that has no recorded response stays pending.
    state["pending_claims"] = ["bull-claim-03", "bear-claim-04", "market-claim-05"]
    state["claim_records"].append(
        {
            "analyst": "market",  # not a researcher; must be ignored for pending
            "accepted": [_claim("market-claim-05", "MARKET_LOW", [_market_ref()["id"]],
                                priority="low")],
            "unresolved": [], "duplicates": [], "discussion": [], "rejected": [],
            "original_reply": "x",
        }
    )
    state["claim_records"][0]["accepted"].append(
        _claim("bull-claim-03", "BULL_PENDING_HIGH", [_market_ref()["id"]], priority="high")
    )
    state["claim_records"][1]["accepted"].append(
        _claim("bear-claim-04", "BEAR_PENDING_HIGH", [_sentiment_ref()["id"]], priority="high")
    )
    block = render_manager_evidence_block(state)
    assert "bull-claim-03" in block
    assert "bear-claim-04" in block
    # A pending id whose claim is not a researcher high-priority claim is excluded.
    assert "market-claim-05" not in block


@pytest.mark.unit
def test_block_includes_valid_evidence_ids_only():
    state = _research_state()
    market = _market_ref()
    block = render_manager_evidence_block(state)
    assert market["id"] in block
    # An evidence id cited by an accepted claim but absent from the brief is
    # never invented into the valid-evidence list.
    state["claim_records"][0]["accepted"][0]["evidence_ids"].append(
        "news_report:0-999"
    )
    block2 = render_manager_evidence_block(state)
    assert "news_report:0-999" not in block2


@pytest.mark.unit
def test_block_carries_existing_quality_limitations():
    state = _research_state()
    state["analyst_quality"] = _partial_quality()
    state.update(REPORTS)
    quality_block = render_quality_summary(state)
    assert quality_block, "fixture must produce a real Stage 1 quality block"
    block = render_manager_evidence_block(state, quality_block=quality_block)
    # The quality limitations are carried in the evidence block exactly once.
    assert quality_block in block
    assert block.count(quality_block) == 1


# --- Renderer: exclusions -------------------------------------------------


@pytest.mark.unit
def test_block_excludes_rejected_claims():
    block = render_manager_evidence_block(_research_state())
    assert "BULL_REJECTED_SENTINEL" not in block


@pytest.mark.unit
def test_block_excludes_duplicate_bodies():
    block = render_manager_evidence_block(_research_state())
    assert "BULL_DUPLICATE_BODY_SENTINEL" not in block


@pytest.mark.unit
def test_block_excludes_raw_replies():
    block = render_manager_evidence_block(_research_state())
    assert "BULL_RAW_REPLY_SENTINEL" not in block
    assert "BEAR_RAW_REPLY_SENTINEL" not in block


@pytest.mark.unit
def test_block_excludes_malformed_and_unknown_responses():
    state = _research_state()
    # An unknown target and a malformed (stance-less) response must not render.
    state["assignment_responses"].append(
        {
            "round": 1, "analyst": "bull", "assigned": ["bear-claim-00"],
            "responses": [
                {"target": "bear-claim-00", "stance": "oppose"},
                {"target": "ghost-claim-99", "stance": "agree"},
                {"target": "bear-claim-00"},
            ],
            "missing": [], "duplicate": ["bear-claim-00"],
            "invalid": ["bear-claim-00"], "unknown": ["ghost-claim-99"],
        }
    )
    block = render_manager_evidence_block(state)
    assert "ghost-claim-99" not in block


@pytest.mark.unit
def test_renderer_is_read_only_and_deterministic():
    state = _research_state()
    before = copy.deepcopy(state)
    first = render_manager_evidence_block(state)
    second = render_manager_evidence_block(state)
    assert first == second, "renderer must be deterministic"
    assert state == before, "renderer must not mutate research_state"


@pytest.mark.unit
def test_empty_state_renders_empty_block():
    assert render_manager_evidence_block({}) == ""
    assert render_manager_evidence_block(None) == ""


@pytest.mark.unit
def test_block_required_dispositions_list_every_disposition_target():
    """Every disposition-eligible high claim appears with id, priority, status, text."""
    state = _research_state()
    block = render_manager_evidence_block(state)
    assert "Required dispositions" in block
    # The exact required id set matches the validation requirements.
    req = manager_requirements(state)
    section = block.split("Required dispositions", 1)[1]
    for cid in req.disposition_claim_ids:
        assert cid in section, f"required disposition {cid} missing from prompt contract"
    # Each target carries its priority, status and text on a deterministic line.
    assert "bull-claim-00 [high] status=accepted" in section
    assert "bear-claim-00 [high] status=accepted" in section
    assert "bull-claim-01 [high] status=unresolved" in section
    assert "BULL_UNRESOLVED_SENTINEL" in section


@pytest.mark.unit
def test_block_labels_unresolved_as_disposition_target_only_not_evidence():
    """An unresolved claim is a disposition target, never accepted evidence."""
    state = _research_state()
    block = render_manager_evidence_block(state)
    accepted_section = block.split("Recorded agree/oppose/unresolved", 1)[0]
    # The unresolved claim body must not appear in the accepted-claims section.
    assert "BULL_UNRESOLVED_SENTINEL" not in accepted_section
    # But it does appear in the required-dispositions section labelled unresolved.
    required_section = block.split("Required dispositions", 1)[1]
    assert "BULL_UNRESOLVED_SENTINEL" in required_section
    assert "status=unresolved" in required_section


@pytest.mark.unit
def test_block_answered_unresolved_not_pending_but_still_required():
    """An answered unresolved high claim leaves pending_claims but stays required."""
    state = _research_state()
    # Give the fixture a genuine pending high claim so the pending section renders.
    state["claim_records"][1]["accepted"].append(
        _claim("bear-claim-04", "BEAR_PENDING_HIGH", [_sentiment_ref()["id"]], priority="high")
    )
    # bull-claim-01 is answered, so it is absent from pending_claims ...
    state["pending_claims"] = ["bear-claim-04"]
    block = render_manager_evidence_block(state)
    pending_section = _section(block, "Pending high-priority claim ids")
    assert "bear-claim-04" in pending_section
    assert "bull-claim-01" not in pending_section
    # ... yet it is still a required disposition in the prompt contract.
    required_section = _section(block, "Required dispositions")
    assert "bull-claim-01" in required_section
    assert "status=unresolved" in required_section


def _section(block: str, header: str) -> str:
    """The text of a block section from ``header`` up to the next blank-line section.

    Sections are separated by a blank line inside the block; returns "" when the
    header is absent.
    """
    if header not in block:
        return ""
    return block.split(header, 1)[1].split("\n\n", 1)[0]


# --- Injection into the real enhanced Manager prompt ----------------------


def _plan():
    # Carries valid dispositions/references so the enhanced-path validation
    # (Stage 2 disposition step) accepts it; this file tests prompt injection.
    return EnhancedResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="Bull evidence is stronger on balance.",
        strategic_actions="Scale in over two weeks; reassess on capex news.",
        action_direction="increase",
        evidence_references=[_market_ref()["id"]],
        dispositions=[
            {"claim_id": "bull-claim-00", "disposition": "agree", "reason": "market"},
            {"claim_id": "bull-claim-01", "disposition": "unresolved", "reason": "open"},
            {"claim_id": "bear-claim-00", "disposition": "oppose", "reason": "weak"},
        ],
    )


def _manager_prompt(state):
    captured = {}
    structured = MagicMock()

    def _structured_invoke(prompt):
        captured["prompt"] = prompt
        return _plan()

    structured.invoke.side_effect = _structured_invoke
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    calls = structured.invoke.call_count
    return captured["prompt"], result, calls


def _manager_state():
    return {
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **REPORTS,
        "analyst_quality": _partial_quality(),
        "research_state": _research_state(),
        "investment_debate_state": {
            "history": "Bull Researcher: x\nBear Researcher: y",
            "bull_history": "Bull Researcher: x",
            "bear_history": "Bear Researcher: y",
            "current_response": "",
            "count": 2,
        },
    }


@pytest.mark.unit
def test_enhanced_manager_prompt_injects_evidence_block():
    prompt, result, calls = _manager_prompt(_manager_state())
    assert "BULL_ACCEPTED_SENTINEL" in prompt
    assert "BEAR_ACCEPTED_SENTINEL" in prompt
    # No extra model call: exactly one structured invoke.
    assert calls == 1
    # Public plan format unchanged.
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_manager_prompt_quality_text_appears_exactly_once():
    state = _manager_state()
    prompt, _result, _calls = _manager_prompt(state)
    quality_block = render_quality_summary(state)
    assert quality_block, "fixture must produce a real Stage 1 quality block"
    # The quality limitations are not duplicated by the evidence block.
    assert prompt.count(quality_block) == 1


@pytest.mark.unit
def test_manager_prompt_excludes_rejected_duplicate_and_raw():
    prompt, _result, _calls = _manager_prompt(_manager_state())
    assert "BULL_REJECTED_SENTINEL" not in prompt
    assert "BULL_DUPLICATE_BODY_SENTINEL" not in prompt
    assert "BULL_RAW_REPLY_SENTINEL" not in prompt
    assert "BEAR_RAW_REPLY_SENTINEL" not in prompt


@pytest.mark.unit
def test_manager_prompt_required_dispositions_match_requirements():
    """The real Manager prompt lists exactly the disposition_claim_ids.

    Uses an answered unresolved high claim that stays out of ``pending_claims``
    but must still appear as a required disposition target.
    """
    state = _manager_state()
    # bull-claim-01 (unresolved high) has been answered, so it is not pending.
    state["research_state"]["pending_claims"] = []
    req = manager_requirements(state["research_state"])
    assert "bull-claim-01" in req.disposition_claim_ids
    assert "bull-claim-01" not in state["research_state"]["pending_claims"]

    prompt, _result, _calls = _manager_prompt(state)
    assert "Required dispositions" in prompt
    section = _section(prompt, "Required dispositions")
    # The exact required id set in the prompt equals disposition_claim_ids.
    listed = [
        line.split()[1]
        for line in section.splitlines()
        if line.startswith("- ")
    ]
    assert set(listed) == set(req.disposition_claim_ids)
    assert listed == list(req.disposition_claim_ids)
    for cid in req.disposition_claim_ids:
        assert cid in section, f"required disposition {cid} missing from Manager prompt"
    # The answered unresolved claim is labelled a disposition target, not evidence.
    assert "bull-claim-01 [high] status=unresolved" in section
    # It is not listed as a pending id (pending_claims is empty here).
    assert "bull-claim-01" not in _section(prompt, "Pending high-priority claim ids")
    # Rejected / duplicate / raw are still excluded from the full prompt.
    assert "BULL_REJECTED_SENTINEL" not in prompt
    assert "BULL_DUPLICATE_BODY_SENTINEL" not in prompt
    assert "BULL_RAW_REPLY_SENTINEL" not in prompt


@pytest.mark.unit
def test_manager_prompt_without_research_state_is_unchanged_in_scope():
    state = _manager_state()
    state.pop("research_state")
    prompt, _result, calls = _manager_prompt(state)
    # No research_state: no evidence block, still exactly one structured call.
    assert "BULL_ACCEPTED_SENTINEL" not in prompt
    assert calls == 1


@pytest.mark.unit
def test_disabled_path_does_not_inject_evidence_block():
    state = _manager_state()
    captured = {}
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("text only")

    def _invoke(prompt):
        captured["prompt"] = prompt
        return MagicMock(content="**Recommendation**: Hold\n\n**Rationale**: x\n\n"
                                 "**Strategic Actions**: y")

    llm.invoke.side_effect = _invoke
    with run_config({"research_enabled": False}):
        create_research_manager(llm)(state)
    assert "BULL_ACCEPTED_SENTINEL" not in captured["prompt"]
