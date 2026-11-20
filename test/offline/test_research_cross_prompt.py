"""Cross-turn prompts are built deterministically from ``research_state``.

A cross-turn (second-and-later) prompt must assemble, without an extra model
call: the shared brief (with excerpts), a deterministic summary of the
researcher's own accepted claims, the opponent's newly accepted claims, the
frozen response assignments, and the relevant quality limits — each item carrying
the source excerpts it rests on. The full debate history and the original
rejected replies stay in ``research_state`` for audit but must NOT appear in the
cross-turn prompt.

The tests capture the prompts the *actual* Bull/Bear nodes send through a compiled
graph and assert what is visible and what is absent.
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

# Sentinels that must live only in research_state (audit), never in a cross prompt.
REJECTED_SENTINEL = "REJECTED_OPENING_SENTINEL_Zx9"
HISTORY_MARKER = "Conversation history of the debate:"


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


def _targets(prompt):
    return re.findall(r"target-id=([^\s:]+)", prompt)


def _bull_reply(prompt):
    """Bull: an accepted fact citing the brief, plus a rejected (no-evidence) claim."""
    brief_id = _first_brief_id(prompt)
    claims = [
        {"text": "RSI at 58", "kind": "fact", "priority": "high",
         "evidence_ids": [brief_id] if brief_id else []},
        # Rejected: a fact with no citation (no_evidence). Its text is kept in
        # original_reply for audit but must never enter a later cross prompt.
        {"text": REJECTED_SENTINEL, "kind": "fact", "priority": "low",
         "evidence_ids": []},
    ]
    payload = {"claims": claims}
    targets = _targets(prompt)
    if targets:
        payload["responses"] = [{"target": t, "stance": "oppose"} for t in targets]
    return AIMessage(content=json.dumps(payload))


def _bear_reply(prompt):
    brief_id = _first_brief_id(prompt)
    payload = {"claims": [
        {"text": "RSI at 58", "kind": "fact", "priority": "high",
         "evidence_ids": [brief_id] if brief_id else []},
    ]}
    targets = _targets(prompt)
    if targets:
        payload["responses"] = [{"target": t, "stance": "agree"} for t in targets]
    return AIMessage(content=json.dumps(payload))


def _text_llm(reply_fn, captured, calls):
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("text only")

    def _invoke(prompt):
        captured.append(prompt)
        calls.append(1)
        return reply_fn(prompt)

    llm.invoke.side_effect = _invoke
    return llm


def _compiled(captured, calls):
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    bull = create_bull_researcher(_text_llm(_bull_reply, captured, calls))
    bear = create_bear_researcher(_text_llm(_bear_reply, captured, calls))

    def manager(_state):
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


def _run():
    captured, calls = [], []
    with run_config({"research_enabled": True, "research_max_cross_rounds": 2,
                     "research_max_assigned_claims_per_round": 3}):
        result = _compiled(captured, calls).invoke(_base_state())
    return result, captured, calls


@pytest.mark.unit
def test_cross_prompt_contains_assigned_items_and_summary_with_excerpts():
    result, captured, calls = _run()
    rs = result["research_state"]

    # The first cross-turn prompt is the first one carrying the summary.
    cross_prompts = [p for p in captured if "Your accepted claims:" in p]
    assert cross_prompts, "no cross-turn prompt was produced"
    prompt = cross_prompts[0]

    # Round-1 bull assignments appear in the first cross prompt.
    round1 = rs["assignments"][1]["bull"]
    assert round1, "bull had no frozen assignments in round 1"
    for cid in round1:
        assert f"target-id={cid}" in prompt, f"round-1 assigned id not visible: {cid}"

    # Every bull assignment across rounds is visible in some cross prompt.
    joined = "\n".join(cross_prompts)
    assigned = [
        cid for round_assign in rs["assignments"].values()
        for cid in round_assign.get("bull", [])
    ]
    for cid in assigned:
        assert f"target-id={cid}" in joined, f"assigned id not visible: {cid}"

    # The researcher's own accepted-claims summary and the opponent's newly
    # accepted claims are present, each with the source excerpt it cites.
    assert "Your accepted claims:" in prompt
    assert "Newly accepted opposing claims:" in prompt
    assert "excerpt id=" in prompt
    assert REPORTS["market_report"][:60] in prompt


@pytest.mark.unit
def test_cross_prompt_omits_full_history_and_rejected_text():
    result, captured, _calls = _run()
    cross_prompts = [p for p in captured if "Your accepted claims:" in p]
    assert cross_prompts
    for prompt in cross_prompts:
        assert HISTORY_MARKER not in prompt, "full history leaked into a cross prompt"
        assert REJECTED_SENTINEL not in prompt, "rejected text leaked into a cross prompt"


@pytest.mark.unit
def test_research_state_retains_history_and_rejected_replies_for_audit():
    result, _captured, _calls = _run()
    rs = result["research_state"]
    # Full debate history is preserved in state.
    assert HISTORY_MARKER not in ""  # sanity: marker is a prompt label, not state
    history = result["investment_debate_state"]["history"]
    assert "Bull Analyst:" in history and "Bear Analyst:" in history
    # The original rejected reply text is kept in the audit records.
    replies = " ".join(str(r.get("original_reply", "")) for r in rs["claim_records"])
    assert REJECTED_SENTINEL in replies, "rejected opening reply must remain for audit"


@pytest.mark.unit
def test_summary_needs_no_extra_model_call():
    result, _captured, calls = _run()
    turns = result["investment_debate_state"]["count"]
    # Exactly one model call per committed turn; the summary adds none.
    assert len(calls) == turns
    assert len(calls) == 6
