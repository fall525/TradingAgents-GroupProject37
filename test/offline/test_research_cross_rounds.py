"""Enhanced research cross rounds (S2 cross-round debate).

After both openings, the enhanced Bull and Bear run at least one complete cross
round, up to the configured ``research_max_cross_rounds`` cap (default 2). A round
counts only after both turns commit; at the cap the route goes to the existing
Research Manager. Each cross turn makes one logical model call and validates new
claims through the same schema/reference/fact/quality/budget path as openings,
with turn-aware ids that preserve the opening id shape.

The compiled graph here uses the real Bull and Bear nodes plus the real
``ConditionalLogic`` router; a small sink node stands in for the Research Manager.
"""

from __future__ import annotations

import json
import re
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.agents.state import AgentState
from tradingagents.dataflows.config import run_config
from tradingagents.graph.conditional_logic import ConditionalLogic

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. "
        "Momentum is constructive. (2026-01-05) The trend held all week."
    ),
    "sentiment_report": "Retail chatter is mixed. (2026-01-07) Sentiment cooled.",
    "news_report": "Fed holds rates steady; capex guidance reiterated.",
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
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


def _first_brief_id(prompt):
    match = re.search(r"id=(\S+)", prompt)
    return match.group(1) if match else None


def _claim_text_reply(prompt, text):
    """A valid claims-envelope text reply citing a real brief id (an opinion)."""
    evidence_id = _first_brief_id(prompt)
    claim = {
        "text": text,
        "kind": "opinion",
        "priority": "high",
        "evidence_ids": [evidence_id] if evidence_id else [],
    }
    return json.dumps({"claims": [claim]})


def _text_llm(reply_fn, captured):
    """A text-only fake model (no structured output): one validated text call."""
    llm = MagicMock()
    llm.invoke.side_effect = lambda prompt: (
        captured.append(prompt) or AIMessage(content=reply_fn(prompt))
    )
    return llm


def _compiled(captured, manager_sink):
    """Bull -> Bear -> (cross rounds) -> Manager sink using the real router."""
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    bull = create_bull_researcher(
        _text_llm(lambda p: _claim_text_reply(p, "Bull case."), captured)
    )
    bear = create_bear_researcher(
        _text_llm(lambda p: _claim_text_reply(p, "Bear case."), captured)
    )

    def manager(_state):
        manager_sink.append(True)
        return {}

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", bull)
    graph.add_node("Bear Researcher", bear)
    graph.add_node("Research Manager", manager)
    graph.add_edge(START, "Bull Researcher")
    path_map = {
        "Bull Researcher": "Bull Researcher",
        "Bear Researcher": "Bear Researcher",
        "Research Manager": "Research Manager",
    }
    for node in ("Bull Researcher", "Bear Researcher"):
        graph.add_conditional_edges(node, logic.should_continue_debate, path_map)
    graph.add_edge("Research Manager", END)
    return graph.compile()


def _run(captured, manager_sink, **config):
    cfg = {"research_enabled": True, **config}
    with run_config(cfg):
        return _compiled(captured, manager_sink).invoke(_base_state())


# --- Caps -------------------------------------------------------------------


@pytest.mark.unit
def test_cap_one_runs_openings_plus_one_complete_cross_round():
    captured, sink = [], []
    result = _run(captured, sink, research_max_cross_rounds=1)
    # Two openings + two cross turns = 4 committed turns, one complete cross round.
    assert result["investment_debate_state"]["count"] == 4
    assert sink == [True]
    assert len(captured) == 4
    rs = result["research_state"]
    assert rs["cross_rounds"] == 1
    assert rs["max_cross_rounds"] == 1
    assert [o["analyst"] for o in rs["openings"]] == ["bull", "bear"]


@pytest.mark.unit
def test_cap_two_runs_openings_plus_two_complete_cross_rounds():
    captured, sink = [], []
    result = _run(captured, sink, research_max_cross_rounds=2)
    assert result["investment_debate_state"]["count"] == 6
    assert sink == [True]
    assert len(captured) == 6
    rs = result["research_state"]
    assert rs["cross_rounds"] == 2
    assert rs["max_cross_rounds"] == 2


@pytest.mark.unit
def test_default_cap_is_two_when_unset():
    captured, sink = [], []
    result = _run(captured, sink)
    assert result["research_state"]["max_cross_rounds"] == 2
    assert result["investment_debate_state"]["count"] == 6


@pytest.mark.unit
@pytest.mark.parametrize("bad", [0, -1, 1.5, "two", True, None])
def test_invalid_cross_round_cap_raises(bad):
    from tradingagents.agents.research_support.research_state import (
        research_max_cross_rounds,
    )

    with run_config({"research_enabled": True, "research_max_cross_rounds": bad}), \
            pytest.raises(ValueError):
        research_max_cross_rounds()


@pytest.mark.unit
def test_cross_turns_use_turn_aware_ids_preserving_opening_ids():
    captured, sink = [], []
    result = _run(captured, sink, research_max_cross_rounds=2)
    rs = result["research_state"]
    records = rs["claim_records"]

    def _ids(rec):
        return [c["id"] for bucket in ("accepted", "duplicates", "discussion", "unresolved")
                for c in rec.get(bucket, [])]

    all_ids = [i for rec in records for i in _ids(rec)]
    assert all_ids
    assert len(all_ids) == len(set(all_ids)), f"duplicate ids: {all_ids}"
    # Opening ids unchanged (``bull-claim-NN``); cross ids are round-prefixed.
    assert any(i.startswith("bull-claim-") for i in all_ids)
    assert any(i.startswith("bear-r1-claim-") for i in all_ids)
    assert any(i.startswith("bull-r2-claim-") for i in all_ids)


# --- Invalid replies --------------------------------------------------------


@pytest.mark.unit
def test_invalid_cross_reply_is_rejected_but_round_still_commits():
    """A malformed cross reply is recorded as rejected; the debate still advances."""
    captured, sink = [], []
    calls = {"n": 0}

    def reply(prompt):
        calls["n"] += 1
        # Openings (calls 1-2) are valid; cross turns (3+) are unparseable.
        if calls["n"] <= 2:
            return _claim_text_reply(prompt, "Opening opinion.")
        return "not json at all"

    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    bull = create_bull_researcher(_text_llm(reply, captured))
    bear = create_bear_researcher(_text_llm(reply, captured))

    def manager(_state):
        sink.append(True)
        return {}

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", bull)
    graph.add_node("Bear Researcher", bear)
    graph.add_node("Research Manager", manager)
    graph.add_edge(START, "Bull Researcher")
    path_map = {"Bull Researcher": "Bull Researcher",
                "Bear Researcher": "Bear Researcher",
                "Research Manager": "Research Manager"}
    for node in ("Bull Researcher", "Bear Researcher"):
        graph.add_conditional_edges(node, logic.should_continue_debate, path_map)
    graph.add_edge("Research Manager", END)

    with run_config({"research_enabled": True, "research_max_cross_rounds": 1}):
        result = graph.compile().invoke(_base_state())

    assert result["investment_debate_state"]["count"] == 4
    assert sink == [True]
    # Every cross turn produced a rejected claim record (not silently dropped).
    cross_records = [
        rec for rec in result["research_state"]["claim_records"]
        if any(r.get("reason") == "unparseable_text_reply" for r in rec["rejected"])
    ]
    assert len(cross_records) == 2


@pytest.mark.unit
def test_runtime_failure_before_a_turn_commits_propagates():
    """A provider error mid-cross-round propagates and does not commit that turn."""
    captured, sink = [], []
    calls = {"n": 0}

    def reply(prompt):
        calls["n"] += 1
        # Let openings and bull's first cross turn succeed; fail on the next Bear.
        if calls["n"] >= 4:
            raise RuntimeError("provider boom")
        return _claim_text_reply(prompt, "Case.")

    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    bull = create_bull_researcher(_text_llm(reply, captured))
    bear = create_bear_researcher(_text_llm(reply, captured))

    def manager(_state):
        sink.append(True)
        return {}

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", bull)
    graph.add_node("Bear Researcher", bear)
    graph.add_node("Research Manager", manager)
    graph.add_edge(START, "Bull Researcher")
    path_map = {"Bull Researcher": "Bull Researcher",
                "Bear Researcher": "Bear Researcher",
                "Research Manager": "Research Manager"}
    for node in ("Bull Researcher", "Bear Researcher"):
        graph.add_conditional_edges(node, logic.should_continue_debate, path_map)
    graph.add_edge("Research Manager", END)

    with run_config({"research_enabled": True, "research_max_cross_rounds": 2}), \
            pytest.raises(RuntimeError, match="provider boom"):
        graph.compile().invoke(_base_state())
    assert sink == []
