"""S2-C-1: per-turn new-claim budget for the enhanced opening.

Each enhanced opening reads ``research_max_new_claims_per_turn`` (default 3) and
``research_max_claim_chars`` (default 600) from the run configuration, validates
both, and applies the same limits to the Bull and the Bear researcher. A claim
over either budget is recorded with its text and a rejection reason; it never
enters accepted evidence. The limits apply only to new claims in the current
opening turn and do not modify previously retained or historical claims, so a
claim beyond the budget that is otherwise valid is not dropped from the audit
trail silently -- it is rejected explicitly.

Coverage:

- defaults and configuration reads;
- validation of out-of-range values;
- the per-turn count limit and the per-claim character limit, on both analysts;
- rejected over-budget text stays out of accepted evidence and out of the debate
  history argument;
- every draft is accounted for explicitly (the count limit is a new-claim limit).
"""

from __future__ import annotations

import pytest

from tradingagents.agents.research_support.claims import (
    DEFAULT_MAX_CLAIM_CHARS,
    DEFAULT_MAX_NEW_CLAIMS_PER_TURN,
    OpeningClaim,
    claim_limits,
    parse_opening_claims,
    validate_claim_limits,
)
from tradingagents.dataflows.config import run_config


def _drafts(n, text="Momentum is constructive", evidence_ids=None, kind="opinion"):
    """``n`` identical-opinion drafts (uncited opinions are always accepted)."""
    return [
        OpeningClaim(
            text=f"{text} {i}",
            kind=kind,
            priority="medium",
            evidence_ids=list(evidence_ids or []),
        )
        for i in range(n)
    ]


# --- Defaults and configuration reads --------------------------------------


def test_defaults_are_3_and_600():
    assert DEFAULT_MAX_NEW_CLAIMS_PER_TURN == 3
    assert DEFAULT_MAX_CLAIM_CHARS == 600


def test_limits_absent_from_config_fall_back_to_defaults():
    with run_config({}):
        assert claim_limits() == (3, 600)


def test_limits_read_from_run_config():
    cfg = {
        "research_max_new_claims_per_turn": 5,
        "research_max_claim_chars": 120,
    }
    with run_config(cfg):
        assert claim_limits() == (5, 120)


def test_string_values_are_coerced():
    cfg = {
        "research_max_new_claims_per_turn": "4",
        "research_max_claim_chars": "250",
    }
    with run_config(cfg):
        assert claim_limits() == (4, 250)


# --- Validation ------------------------------------------------------------


@pytest.mark.parametrize("value", [0, -1, -5])
def test_non_positive_count_is_invalid(value):
    with pytest.raises(ValueError):
        validate_claim_limits(value, 600)


@pytest.mark.parametrize("value", [0, -1, -5])
def test_non_positive_chars_is_invalid(value):
    with pytest.raises(ValueError):
        validate_claim_limits(3, value)


@pytest.mark.parametrize("value", [True, False, 3.5, "abc", None])
def test_wrong_type_is_invalid(value):
    with pytest.raises(ValueError):
        validate_claim_limits(value, 600)


@pytest.mark.parametrize("value", [True, False, 3.5, "abc", None])
def test_wrong_chars_type_is_invalid(value):
    with pytest.raises(ValueError):
        validate_claim_limits(3, value)


def test_valid_limits_pass_through():
    assert validate_claim_limits(5, 100) == (5, 100)


# --- Count limit -----------------------------------------------------------


def test_count_limit_rejects_over_budget_claims_with_text_and_reason():
    result = parse_opening_claims(
        _drafts(5),
        [],
        analyst="bull",
        max_new_claims_per_turn=3,
    )
    assert [c["text"] for c in result["discussion"]] == [
        "Momentum is constructive 0",
        "Momentum is constructive 1",
        "Momentum is constructive 2",
    ]
    over = [r for r in result["rejected"] if r["reason"] == "over_claim_budget"]
    assert len(over) == 2
    # Each rejected claim carries its text so the audit trail is complete.
    assert [r["text"] for r in over] == [
        "Momentum is constructive 3",
        "Momentum is constructive 4",
    ]


def test_count_limit_accounts_for_every_draft_explicitly():
    """Rejections are explicit records; every draft is accounted for."""
    result = parse_opening_claims(
        _drafts(5),
        [],
        analyst="bear",
        max_new_claims_per_turn=3,
    )
    # Every drafted claim is accounted for: accepted + rejected == drafted.
    accounted = (
        len(result["accepted"])
        + len(result["discussion"])
        + len(result["unresolved"])
        + len(result["rejected"])
    )
    assert accounted == 5


def test_count_limit_default_applies():
    result = parse_opening_claims(_drafts(5), [], analyst="bull")
    # Default budget is 3, so two claims are over budget.
    over = [r for r in result["rejected"] if r["reason"] == "over_claim_budget"]
    assert len(over) == 2


# --- Character limit -------------------------------------------------------


def test_char_limit_rejects_over_long_claim_with_text_and_reason():
    long_text = "x" * 50
    result = parse_opening_claims(
        _drafts(3, text=long_text),
        [],
        analyst="bull",
        max_claim_chars=20,
    )
    assert result["accepted"] == []
    over = [r for r in result["rejected"] if r["reason"] == "over_claim_chars"]
    assert len(over) == 3
    assert all(r["text"] == f"{long_text} {i}" for i, r in enumerate(over))


def test_char_limit_keeps_claim_at_boundary():
    text = "y" * 20
    result = parse_opening_claims(
        [OpeningClaim(text=text, kind="opinion", priority="low", evidence_ids=[])],
        [],
        analyst="bull",
        max_claim_chars=20,
    )
    assert [c["text"] for c in result["discussion"]] == [text]


def test_char_limit_default_applies():
    long_text = "z" * 601
    result = parse_opening_claims(
        [OpeningClaim(text=long_text, kind="opinion", priority="low", evidence_ids=[])],
        [],
        analyst="bull",
    )
    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "over_claim_chars"


# --- Rejected text stays outside accepted evidence -------------------------


def test_over_budget_text_absent_from_accepted_and_argument():
    from tradingagents.agents.research_support.claims import _argument_text

    result = parse_opening_claims(
        _drafts(5),
        [],
        analyst="bull",
        max_new_claims_per_turn=2,
    )
    accepted_texts = {c["text"] for c in result["accepted"]}
    assert "Momentum is constructive 4" not in accepted_texts
    argument = _argument_text("bull", "raw", result)
    assert "Momentum is constructive 4" not in argument


# --- Both researchers receive the same limits ------------------------------


def test_both_researchers_use_configured_limits():
    """A compiled debate with a small budget rejects on both sides."""
    from unittest.mock import MagicMock

    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.graph import END, START, StateGraph

    from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
    from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
    from tradingagents.agents.state import AgentState

    reports = {
        "market_report": "NVDA closed at 100.5, with RSI at 58.",
        "sentiment_report": "Sentiment mixed.",
        "news_report": "Fed held rates.",
        "fundamentals_report": "Revenue beat.",
    }
    state = {
        "messages": [HumanMessage(content="NVDA")],
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": "2026-01-09",
        "instrument_context": "NVDA",
        **reports,
        "analyst_quality": {
            a: {"analyst": a, "status": "ok", "findings": [], "coverage": {}}
            for a in ("market", "sentiment", "news", "fundamentals")
        },
        "investment_debate_state": {
            "history": "", "bull_history": "", "bear_history": "",
            "current_response": "", "count": 0,
        },
    }

    def _fake_llm():
        llm = MagicMock()
        structured = MagicMock()
        # Four uncited opinions: with a budget of 2, two are over budget.
        structured.invoke.side_effect = lambda prompt: [
            OpeningClaim(text=f"claim {i}", kind="opinion", priority="low",
                         evidence_ids=[])
            for i in range(4)
        ]
        llm.with_structured_output.return_value = structured
        llm.invoke.side_effect = lambda prompt: AIMessage(content="text")
        return llm

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(_fake_llm()))
    graph.add_node("Bear Researcher", create_bear_researcher(_fake_llm()))
    graph.add_edge(START, "Bull Researcher")
    graph.add_edge("Bull Researcher", "Bear Researcher")
    graph.add_edge("Bear Researcher", END)

    cfg = {
        "research_enabled": True,
        "research_max_new_claims_per_turn": 2,
        "research_max_claim_chars": 600,
    }
    with run_config(cfg):
        result = graph.compile().invoke(state)

    records = {r["analyst"]: r for r in result["research_state"]["claim_records"]}
    for analyst in ("bull", "bear"):
        assert len(records[analyst]["discussion"]) == 2
        over = [r for r in records[analyst]["rejected"]
                if r["reason"] == "over_claim_budget"]
        assert len(over) == 2


def test_invalid_config_limit_fails_loudly():
    """A run configured with a non-positive budget fails rather than silently."""
    with run_config({"research_max_new_claims_per_turn": 0}), pytest.raises(ValueError):
        claim_limits()


def test_count_limit_bounds_accepted_facts_and_excludes_rejected_text():
    """With valid cited facts, the count bounds accepted evidence; extra facts
    are rejected with their text and never appear in accepted evidence."""
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    state = {
        "company_of_interest": "NVDA",
        "trade_date": "2026-01-09",
        "market_report": "NVDA closed at 100.5, with RSI at 58.",
        "sentiment_report": "Sentiment mixed.",
        "news_report": "Fed held rates.",
        "fundamentals_report": "Revenue beat.",
        "analyst_quality": {
            a: {
                "schema_version": "1.0",
                "analyst": a,
                "symbol": "NVDA",
                "trade_date": "2026-01-09",
                "report_md": reports[a],
                "status": "ok",
                "findings": [],
                "coverage": {},
            }
            for a in ("market", "sentiment", "news", "fundamentals")
            for reports in [{
                "market": "NVDA closed at 100.5, with RSI at 58.",
                "sentiment": "Sentiment mixed.",
                "news": "Fed held rates.",
                "fundamentals": "Revenue beat.",
            }]
        },
    }
    refs = build_research_state(state, phase="opening")["evidence_refs"]
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    drafts = [
        OpeningClaim(text="The RSI was 58", kind="fact", priority="high",
                     evidence_ids=[market_id]),
        OpeningClaim(text="The stock closed at 100.5", kind="fact", priority="high",
                     evidence_ids=[market_id]),
        OpeningClaim(text="A third fact", kind="fact", priority="low",
                     evidence_ids=[market_id]),
    ]
    result = parse_opening_claims(
        drafts, refs, analyst="bull",
        reports={
            "market_report": state["market_report"],
            "sentiment_report": state["sentiment_report"],
            "news_report": state["news_report"],
            "fundamentals_report": state["fundamentals_report"],
        },
        trade_date="2026-01-09",
        max_new_claims_per_turn=2,
    )
    accepted_texts = [c["text"] for c in result["accepted"]]
    assert accepted_texts == ["The RSI was 58", "The stock closed at 100.5"]
    over = [r for r in result["rejected"] if r["reason"] == "over_claim_budget"]
    assert [r["text"] for r in over] == ["A third fact"]
    assert "A third fact" not in accepted_texts


def test_claim_rejected_for_other_reason_does_not_consume_budget():
    """A claim rejected for a non-budget reason leaves the new-claim budget
    intact, so the limit never displaces an otherwise-valid claim."""
    result = parse_opening_claims(
        [
            OpeningClaim(text="uncited fact", kind="fact", priority="high",
                         evidence_ids=[]),  # rejected: no_evidence
            OpeningClaim(text="ok one", kind="opinion", priority="low",
                         evidence_ids=[]),
            OpeningClaim(text="ok two", kind="opinion", priority="low",
                         evidence_ids=[]),
        ],
        [],
        analyst="bull",
        max_new_claims_per_turn=2,
    )
    assert [c["text"] for c in result["discussion"]] == ["ok one", "ok two"]
    assert [r["reason"] for r in result["rejected"]] == ["no_evidence"]

