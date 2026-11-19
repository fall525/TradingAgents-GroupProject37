"""Cross-round claim assignment and response flow (Stage 2 enhanced research).

At the start of each cross round each side is assigned a frozen, finite set of
the opponent's not-yet-assigned accepted/unresolved claim ids, ordered by a
stable priority (high -> medium -> low, then discovery order) and capped by a
finite budget. Overflow and newly introduced claims stay pending for later
rounds. The assigned ids are placed in the actual cross-turn prompt, and the
reply must give exactly one ``agree`` / ``oppose`` / ``unresolved`` response per
assigned id. Missing, duplicate and unknown targets are recorded; unanswered
and unassigned items stay pending. Response stance is stored separately from the
fact-check verdicts.

The helper tests exercise the assignment/response functions directly; the final
compiled-graph test checks the assigned ids reach the cross-turn prompt and that
the flow works across two rounds.
"""

from __future__ import annotations

import json
import re
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.research_support.research_state import (
    assign_cross_round,
    parse_claim_responses,
    record_assignment_response,
    research_max_assigned_claims_per_round,
)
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


def _claim(cid, text="claim", priority="high", kind="fact"):
    return {
        "id": cid,
        "text": text,
        "kind": kind,
        "priority": priority,
        "stance": "bullish" if cid.startswith("bull") else "bearish",
        "evidence_ids": [],
        "supporting_only": False,
        "fact_check": {"verdict": "report_consistent"},
    }


def _snapshot(records):
    """A minimal research_state carrying prior claim records for assignment."""
    return {
        "schema_version": "1",
        "snapshot_id": "x" * 64,
        "shared_brief": {"ticker": "NVDA", "trade_date": TRADE_DATE, "evidence_refs": []},
        "evidence_refs": [],
        "openings": [{"analyst": "bull", "phase": "opening"},
                     {"analyst": "bear", "phase": "opening"}],
        "claim_records": records,
        "expected_actor": "bull",
        "cross_rounds": 0,
        "max_cross_rounds": 2,
    }


def _record(analyst, accepted=(), unresolved=()):
    return {
        "analyst": analyst,
        "accepted": list(accepted),
        "unresolved": list(unresolved),
        "duplicates": [],
        "discussion": [],
        "rejected": [],
    }


# --- Assignment freeze, ordering and budget --------------------------------


@pytest.mark.unit
def test_assignment_freezes_opposing_claim_ids_per_side():
    snapshot = _snapshot([
        _record("bear", accepted=[_claim("bear-claim-00"), _claim("bear-claim-01")]),
        _record("bull", accepted=[_claim("bull-claim-00")]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 5}):
        updated = assign_cross_round(snapshot, 1)
    frozen = updated["assignments"][1]
    # Each side is assigned the opponent's claim ids, not its own.
    assert frozen["bull"] == ["bear-claim-00", "bear-claim-01"]
    assert frozen["bear"] == ["bull-claim-00"]


@pytest.mark.unit
def test_assignment_is_stable_and_does_not_mutate_input():
    snapshot = _snapshot([_record("bear", accepted=[_claim("bear-claim-00")])])
    before = json.dumps(snapshot, sort_keys=True)
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 5}):
        first = assign_cross_round(snapshot, 1)
    assert json.dumps(snapshot, sort_keys=True) == before
    # Re-freezing the same round is idempotent (frozen snapshot).
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 5}):
        again = assign_cross_round(first, 1)
    assert again["assignments"][1] == first["assignments"][1]


@pytest.mark.unit
def test_assignment_orders_by_priority_then_discovery():
    snapshot = _snapshot([
        _record("bear", accepted=[
            _claim("bear-claim-00", priority="low"),
            _claim("bear-claim-01", priority="high"),
            _claim("bear-claim-02", priority="medium"),
            _claim("bear-claim-03", priority="high"),
        ]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 5}):
        updated = assign_cross_round(snapshot, 1)
    # high (in discovery order) before medium before low.
    assert updated["assignments"][1]["bull"] == [
        "bear-claim-01", "bear-claim-03", "bear-claim-02", "bear-claim-00",
    ]


@pytest.mark.unit
def test_assignment_respects_finite_budget_and_keeps_overflow_pending():
    snapshot = _snapshot([
        _record("bear", accepted=[
            _claim("bear-claim-00", priority="high"),
            _claim("bear-claim-01", priority="high"),
            _claim("bear-claim-02", priority="high"),
        ]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 2}):
        updated = assign_cross_round(snapshot, 1)
    assert updated["assignments"][1]["bull"] == ["bear-claim-00", "bear-claim-01"]
    assert "bear-claim-02" in updated["pending_claims"]
    assert "bear-claim-02" not in updated["assignments"][1]["bull"]


@pytest.mark.unit
def test_unresolved_opposing_claims_are_assignable():
    snapshot = _snapshot([
        _record("bear", unresolved=[_claim("bear-claim-00", priority="medium")]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 5}):
        updated = assign_cross_round(snapshot, 1)
    assert updated["assignments"][1]["bull"] == ["bear-claim-00"]


@pytest.mark.unit
@pytest.mark.parametrize("bad", [0, -3, 1.5, "two", True, None])
def test_invalid_assignment_budget_raises(bad):
    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": bad}), \
            pytest.raises(ValueError):
        research_max_assigned_claims_per_round()


# --- Response parsing -------------------------------------------------------


@pytest.mark.unit
def test_one_response_per_assigned_id_is_required():
    assigned = ["bear-claim-00", "bear-claim-01"]
    raw = {"responses": [
        {"target": "bear-claim-00", "stance": "oppose", "reason": "overstated"},
        {"target": "bear-claim-01", "stance": "agree"},
    ]}
    parsed = parse_claim_responses(raw, assigned)
    assert parsed["missing"] == []
    assert [r["target"] for r in parsed["responses"]] == assigned
    assert {r["stance"] for r in parsed["responses"]} == {"agree", "oppose"}


@pytest.mark.unit
def test_missing_duplicate_and_unknown_targets_are_recorded():
    assigned = ["bear-claim-00", "bear-claim-01"]
    raw = {"responses": [
        {"target": "bear-claim-00", "stance": "agree"},
        {"target": "bear-claim-00", "stance": "oppose"},   # duplicate
        {"target": "bear-claim-99", "stance": "unresolved"},  # unknown
    ]}
    parsed = parse_claim_responses(raw, assigned)
    assert parsed["missing"] == ["bear-claim-01"]
    assert parsed["duplicate"] == ["bear-claim-00"]
    assert parsed["unknown"] == ["bear-claim-99"]
    # The first valid response stands; the duplicate does not overwrite it.
    assert parsed["responses"][0]["stance"] == "agree"


@pytest.mark.unit
def test_invalid_stance_is_recorded_not_accepted():
    assigned = ["bear-claim-00"]
    raw = {"responses": [{"target": "bear-claim-00", "stance": "maybe"}]}
    parsed = parse_claim_responses(raw, assigned)
    assert parsed["responses"] == []
    assert parsed["missing"] == ["bear-claim-00"]
    assert parsed["invalid"] == ["bear-claim-00"]


@pytest.mark.unit
def test_unparseable_response_reply_marks_all_assigned_missing():
    parsed = parse_claim_responses("not json", ["bear-claim-00", "bear-claim-01"])
    assert parsed["missing"] == ["bear-claim-00", "bear-claim-01"]
    assert parsed["responses"] == []


# --- Response recording keeps stance separate and pending consistent --------


@pytest.mark.unit
def test_recorded_responses_store_stance_separately_from_fact_check():
    snapshot = _snapshot([])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 3}):
        snapshot = assign_cross_round(
            _snapshot([_record("bear", accepted=[_claim("bear-claim-00")])]), 1
        )
    raw = {"responses": [{"target": "bear-claim-00", "stance": "oppose"}]}
    updated = record_assignment_response(snapshot, 1, "bull", raw)
    entries = updated["assignment_responses"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["round"] == 1 and entry["analyst"] == "bull"
    response = entry["responses"][0]
    assert response["target"] == "bear-claim-00"
    assert response["stance"] == "oppose"
    # Stance is not a fact-check verdict, and no fact_check field is imposed here.
    assert "fact_check" not in response
    assert response["stance"] != "report_consistent"


@pytest.mark.unit
def test_unanswered_and_unassigned_stay_pending():
    snapshot = _snapshot([
        _record("bear", accepted=[_claim("bear-claim-00"), _claim("bear-claim-01")]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 2}):
        snapshot = assign_cross_round(snapshot, 1)
    # Answer only one of the two assigned ids.
    raw = {"responses": [{"target": "bear-claim-00", "stance": "agree"}]}
    updated = record_assignment_response(snapshot, 1, "bull", raw)
    # The unanswered assigned id remains pending for a later round.
    assert "bear-claim-01" in updated["pending_claims"]
    assert "bear-claim-00" not in updated["pending_claims"]


# --- Two-round flow ---------------------------------------------------------


@pytest.mark.unit
def test_assignment_flow_across_two_rounds():
    # Round 1: bear has three high claims, budget 2 -> two assigned, one pending.
    snapshot = _snapshot([
        _record("bear", accepted=[
            _claim("bear-claim-00"), _claim("bear-claim-01"), _claim("bear-claim-02"),
        ]),
    ])
    with run_config({"research_enabled": True, "research_max_assigned_claims_per_round": 2}):
        snapshot = assign_cross_round(snapshot, 1)
        assert snapshot["assignments"][1]["bull"] == ["bear-claim-00", "bear-claim-01"]
        assert "bear-claim-02" in snapshot["pending_claims"]
        # Bull answers both assigned ids round 1.
        snapshot = record_assignment_response(snapshot, 1, "bull", {"responses": [
            {"target": "bear-claim-00", "stance": "agree"},
            {"target": "bear-claim-01", "stance": "oppose"},
        ]})

        # A new bear claim appears (introduced during round 1).
        snapshot["claim_records"].append(
            _record("bear", accepted=[_claim("bear-claim-03", priority="low")])
        )

        # Round 2: the overflow and the new claim become assignable.
        snapshot = assign_cross_round(snapshot, 2)

    assert snapshot["assignments"][2]["bull"] == ["bear-claim-02", "bear-claim-03"]
    # Already-answered ids are not re-assigned.
    assert "bear-claim-00" not in snapshot["assignments"][2]["bull"]
    assert "bear-claim-01" not in snapshot["assignments"][2]["bull"]


# --- Actual cross-turn prompt carries the assigned ids ----------------------


def _first_brief_id(prompt):
    match = re.search(r"id=(\S+)", prompt)
    return match.group(1) if match else None


def _reply(prompt, text):
    """A valid claims-envelope reply that also echoes any assigned-id responses."""
    evidence_id = _first_brief_id(prompt)
    claim = {"text": text, "kind": "opinion", "priority": "high",
             "evidence_ids": [evidence_id] if evidence_id else []}
    payload = {"claims": [claim]}
    targets = re.findall(r"target-id=([^\s:]+)", prompt)
    if targets:
        payload["responses"] = [{"target": t, "stance": "oppose"} for t in targets]
    return json.dumps(payload)


def _text_llm(reply_fn, captured):
    llm = MagicMock()
    llm.invoke.side_effect = lambda prompt: (
        captured.append(prompt) or AIMessage(content=reply_fn(prompt))
    )
    return llm


def _compiled(captured, sink):
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    bull = create_bull_researcher(_text_llm(lambda p: _reply(p, "Bull case."), captured))
    bear = create_bear_researcher(_text_llm(lambda p: _reply(p, "Bear case."), captured))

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
    return graph.compile()


@pytest.mark.unit
def test_cross_turn_prompt_lists_assigned_ids_and_records_responses():
    captured, sink = [], []
    with run_config({"research_enabled": True, "research_max_cross_rounds": 2,
                     "research_max_assigned_claims_per_round": 3}):
        result = _compiled(captured, sink).invoke(_base_state())

    rs = result["research_state"]
    # Round 1 freezes assignments for both sides.
    assert 1 in rs["assignments"]
    bull_assigned = rs["assignments"][1]["bull"]
    bear_assigned = rs["assignments"][1]["bear"]
    assert bull_assigned and bear_assigned

    # The assigned ids appear in an actual cross-turn prompt (not the openings).
    cross_prompts = [p for p in captured if "Assigned opposing claims" in p]
    assert cross_prompts
    joined = "\n".join(cross_prompts)
    for cid in bull_assigned + bear_assigned:
        assert cid in joined

    # Responses were recorded for the assigned ids.
    answered = {
        (entry["round"], entry["analyst"]): {
            r["target"]: r["stance"] for r in entry["responses"]
        }
        for entry in rs["assignment_responses"]
    }
    assert answered  # at least one side responded
    for (_round, _analyst), mapping in answered.items():
        assert mapping
        assert set(mapping.values()) <= {"agree", "oppose", "unresolved"}
