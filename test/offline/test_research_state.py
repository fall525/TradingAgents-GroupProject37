"""S2-B-1: the optional ``research_state`` channel for serial Stage 2 writes.

Design reference: S2-B-1.

In enhanced mode (``research_enabled``) the Bull researcher initializes a
``research_state`` snapshot on its first turn and returns it whole; the Bear
researcher reads that same snapshot for its report material. ``research_state``
is an optional ``AgentState`` key (``NotRequired[dict]``) updated by LangGraph's
default whole-value update, because the Bull and Bear run serially — no reducer
is used.

The snapshot pins:

- ``schema_version`` (initial ``"1"``), ``snapshot_id``, ``phase`` and
  ``shared_brief``;
- an ``evidence_refs`` list where every reference names its source report and a
  half-open ``[start, end)`` Python character span into the original report, with
  a deterministically selected literal excerpt;
- a per-excerpt ``date`` that is explicit even when unknown (``None``).

Excerpts dated after ``trade_date`` are excluded from eligible material. Stage 1
quality is still read from the original ``analyst_quality`` channel.

The compiled-graph tests use the real Bull and Bear nodes with fake models and
assert that the caller may omit ``research_state``, that the Bull writes the
snapshot, and that both prompts carry the same brief. The checkpoint-signature
and disabled-path cases round out the S2-B-1 scope. Opening independence is a
separate (next) commit and is not covered here.

Requirement scope: see S2-B-1 (no REQ id assigned yet; the trace-matrix row is
added when the requirement entry is registered).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.agents.state import AgentState
from tradingagents.dataflows.config import run_config

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. "
        "Momentum is constructive. (2026-01-05) The trend held all week."
    ),
    "sentiment_report": "Retail chatter is mixed. (2026-01-07) Sentiment cooled.",
    # An explicit future date relative to TRADE_DATE -> excluded from material.
    "news_report": "Fed holds rates. (2026-02-01) A later headline that must not be used.",
    # No date anywhere -> its excerpt date is explicitly unknown (None).
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
}

BRIEF_HEADING = "Shared research brief"


def _quality():
    """All-ok Stage 1 envelopes read from the original analyst_quality channel."""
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


def _base_state(include_research_state=False):
    state = {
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
    if include_research_state:
        state["research_state"] = None
    return state


def _recording_llm(captured, text="argument"):
    """A fake model that records the prompt it receives and returns plain text."""
    llm = MagicMock()
    llm.invoke.side_effect = lambda prompt: (
        captured.append(prompt) or AIMessage(content=text)
    )
    return llm


def _compiled_debate(captured, bull_text="Bull case: growth dominates.",
                     bear_text="Bear case: valuation is stretched."):
    """A small compiled graph running the real Bull then Bear nodes, serially."""
    bull_llm = _recording_llm(captured, bull_text)
    bear_llm = _recording_llm(captured, bear_text)

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(bull_llm))
    graph.add_node("Bear Researcher", create_bear_researcher(bear_llm))
    graph.add_edge(START, "Bull Researcher")
    graph.add_edge("Bull Researcher", "Bear Researcher")
    graph.add_edge("Bear Researcher", END)
    return graph.compile()


def _brief_block(prompt):
    """The shared-brief section of a captured prompt, as one normalized string."""
    if BRIEF_HEADING not in prompt:
        return ""
    return prompt.split(BRIEF_HEADING, 1)[1].split("\n\n", 1)[0].strip()


# --- State channel wiring ---------------------------------------------------


@pytest.mark.unit
def test_research_state_is_an_optional_agent_state_key():
    """S2-B-1: research_state is declared on AgentState and is optional."""
    from typing import NotRequired, get_args, get_origin

    annotations = AgentState.__annotations__
    assert "research_state" in annotations
    annotation = annotations["research_state"]
    assert get_origin(annotation) is get_origin(NotRequired[dict])
    assert get_args(annotation) == (dict,)


# --- Compiled graph with the real nodes -------------------------------------


@pytest.mark.unit
def test_caller_can_omit_research_state():
    """S2-B-1: a caller that never supplies research_state still runs."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    assert result["research_state"]
    assert len(captured) == 2


@pytest.mark.unit
def test_bull_writes_the_full_snapshot():
    """S2-B-1: Bull initializes schema_version/snapshot_id/phase/shared_brief."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    snapshot = result["research_state"]
    assert snapshot["schema_version"] == "1"
    assert isinstance(snapshot["snapshot_id"], str) and len(snapshot["snapshot_id"]) == 64
    assert snapshot["phase"] == "opening"
    assert snapshot["shared_brief"]
    assert isinstance(snapshot["evidence_refs"], list) and snapshot["evidence_refs"]


@pytest.mark.unit
def test_evidence_refs_carry_report_and_char_span():
    """S2-B-1: every reference names its report and a [start, end) char span."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    by_report = {ref["report"]: ref for ref in result["research_state"]["evidence_refs"]}
    assert "market_report" in by_report
    ref = by_report["market_report"]
    start, end = ref["char_span"]
    assert 0 <= start < end <= len(REPORTS["market_report"])
    # The excerpt is the literal slice of the original report at the span.
    assert REPORTS["market_report"][start:end] == ref["excerpt"]
    assert ref["excerpt"] in REPORTS["market_report"]


@pytest.mark.unit
def test_snapshot_id_is_stable_hash_of_inputs():
    """S2-B-1: snapshot_id is a SHA-256 of ticker+date+reports; stable in phase."""
    import hashlib

    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    expected = hashlib.sha256(
        "\x1f".join(["NVDA", TRADE_DATE, *REPORTS.values()]).encode()
    ).hexdigest()
    assert result["research_state"]["snapshot_id"] == expected


# --- Same brief for both researchers ----------------------------------------


@pytest.mark.unit
def test_bull_and_bear_use_the_same_brief():
    """S2-B-1: both prompts embed byte-identical shared-brief material."""
    captured = []
    with run_config({"research_enabled": True}):
        _compiled_debate(captured).invoke(_base_state())
    bull_prompt, bear_prompt = captured[0], captured[1]
    bull_brief = _brief_block(bull_prompt)
    bear_brief = _brief_block(bear_prompt)
    assert bull_brief
    assert bull_brief == bear_brief


# --- Eligibility rules ------------------------------------------------------


@pytest.mark.unit
def test_future_dated_excerpt_is_excluded():
    """S2-B-1: a future-dated passage is filtered; a past passage stays eligible.

    The date rule applies per source passage, so the report is not dropped
    wholesale: its past/undated passage is retained and only the future-dated
    passage is removed from the brief and both prompts.
    """
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    refs = [ref for ref in result["research_state"]["evidence_refs"] if ref["report"] == "news_report"]
    assert refs, "the report's past passage must still be represented"
    brief_text = " ".join(ref["excerpt"] for ref in refs)
    assert "Fed holds rates" in brief_text
    assert "later headline that must not be used" not in brief_text
    bull_prompt, bear_prompt = captured[0], captured[1]
    for prompt in (bull_prompt, bear_prompt):
        assert "later headline that must not be used" not in prompt


# --- Passage-level date filtering (both cases inside one report) ------------

# Case 1: one report with a past passage and a future passage, both inside the
# excerpt window. Only the past passage is eligible; the future one is dropped
# before excerpt selection, so the report is still represented by its past text.
_MIXED_REPORT = (
    "Sales grew 12 percent. (2026-01-05) Backlog is at a record high. "
    "(2026-02-01) A future guidance cut that must never be cited. "
    "Margins held steady through the quarter and management reiterated plans."
)
_PAST_MARK = "Backlog is at a record high"
_FUTURE_MARK = "A future guidance cut that must never be cited"

# Case 2: the past passage sits inside the excerpt window and the future passage
# is beyond it. Selecting the excerpt must not pull the later future passage in,
# and the past passage must survive.
_PAST_IN_WINDOW_REPORT = (
    "(2026-01-05) Momentum is constructive and the 50-day average is rising, "
    "with volume confirming the trend over the whole week. "
    + "Filler analysis text that continues well beyond the first excerpt window "
    "so the later passage is not captured. " * 3
    + "(2026-02-01) A far-future passage that must never be cited."
)
_PAST_IN_WINDOW_MARK = "Momentum is constructive"
_FAR_FUTURE_MARK = "A far-future passage that must never be cited"


def _state_with_market(market_text):
    state = _base_state()
    state["market_report"] = market_text
    # Keep the market envelope identity-consistent with the substituted report.
    state["analyst_quality"]["market"]["report_md"] = market_text
    return state


def _assert_passage_in_prompts(captured, mark, present):
    for prompt in captured:
        if present:
            assert mark in prompt, f"expected passage missing: {mark}"
        else:
            assert mark not in prompt, f"filtered passage leaked: {mark}"


@pytest.mark.unit
def test_both_passages_inside_window_keep_past_drop_future():
    """Case 1: past+future passages in one window -> keep past, drop future."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_state_with_market(_MIXED_REPORT))

    refs = result["research_state"]["evidence_refs"]
    market = [ref for ref in refs if ref["report"] == "market_report"]
    assert market, "the report's past passage must still be represented"
    brief_text = " ".join(ref["excerpt"] for ref in refs)
    assert _PAST_MARK in brief_text
    assert _FUTURE_MARK not in brief_text
    assert _FUTURE_MARK not in result["research_state"]["shared_brief"]["rendered"]

    # Literal excerpt + span preserved in the original report.
    for ref in market:
        start, end = ref["char_span"]
        assert _MIXED_REPORT[start:end] == ref["excerpt"]

    _assert_passage_in_prompts(captured, _PAST_MARK, present=True)
    _assert_passage_in_prompts(captured, _FUTURE_MARK, present=False)


@pytest.mark.unit
def test_past_in_window_future_beyond_window():
    """Case 2: past inside the excerpt window, future beyond it."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_state_with_market(_PAST_IN_WINDOW_REPORT))

    refs = result["research_state"]["evidence_refs"]
    market = [ref for ref in refs if ref["report"] == "market_report"]
    assert market
    brief_text = " ".join(ref["excerpt"] for ref in refs)
    assert _PAST_IN_WINDOW_MARK in brief_text
    assert _FAR_FUTURE_MARK not in brief_text

    for ref in market:
        start, end = ref["char_span"]
        assert _PAST_IN_WINDOW_REPORT[start:end] == ref["excerpt"]

    _assert_passage_in_prompts(captured, _PAST_IN_WINDOW_MARK, present=True)
    _assert_passage_in_prompts(captured, _FAR_FUTURE_MARK, present=False)


# --- Future passage ahead of the valid one (S2-B-1 regression) --------------

_FUTURE_THEN_PAST = "(2026-02-01) FUTURE_ONLY. (2026-01-05) PAST_OK."


def _assert_past_kept_future_dropped(captured, result, report_text):
    """PAST_OK survives in brief + both prompts; FUTURE_ONLY appears nowhere."""
    refs = [ref for ref in result["research_state"]["evidence_refs"] if ref["report"] == "market_report"]
    assert refs, "the valid past passage must still be represented"
    brief_text = " ".join(ref["excerpt"] for ref in result["research_state"]["evidence_refs"])
    assert "PAST_OK" in brief_text
    assert "FUTURE_ONLY" not in brief_text
    assert "FUTURE_ONLY" not in result["research_state"]["shared_brief"]["rendered"]
    for ref in refs:
        start, end = ref["char_span"]
        assert report_text[start:end] == ref["excerpt"]
    for prompt in captured:
        assert "PAST_OK" in prompt
        assert "FUTURE_ONLY" not in prompt


@pytest.mark.unit
@pytest.mark.parametrize("prefix", ["", "\n  "], ids=["as-written", "leading-whitespace"])
def test_future_passage_before_past_keeps_past(prefix):
    """A future passage first, then a valid past passage: keep PAST_OK."""
    text = prefix + _FUTURE_THEN_PAST
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_state_with_market(text))
    _assert_past_kept_future_dropped(captured, result, text)


# --- Two date markers in one sentence (S2-B-1 regression) -------------------

_TWO_DATES_ONE_SENTENCE = "(2026-01-05) PAST_OK; (2026-02-01) FUTURE_ONLY."


@pytest.mark.unit
def test_second_date_marker_starts_a_new_passage():
    """A later date marker in the same sentence starts a new (future) passage."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_state_with_market(_TWO_DATES_ONE_SENTENCE))
    _assert_past_kept_future_dropped(captured, result, _TWO_DATES_ONE_SENTENCE)


@pytest.mark.unit
def test_unknown_date_is_recorded_explicitly():
    """S2-B-1: an excerpt with no date keeps an explicit unknown (None) date."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(_base_state())
    by_report = {ref["report"]: ref for ref in result["research_state"]["evidence_refs"]}
    assert "fundamentals_report" in by_report
    assert by_report["fundamentals_report"]["date"] is None


@pytest.mark.unit
def test_stage1_quality_is_read_from_analyst_quality():
    """S2-B-1: a report-level error excludes that report from eligible material."""
    captured = []
    state = _base_state()
    state["analyst_quality"] = {
        **_quality(),
        "market": {
            **_quality()["market"],
            "status": "ok",
            "findings": [{"id": "D-2", "severity": "error", "message": "x", "evidence": "e"}],
            "coverage": {},
        },
    }
    with run_config({"research_enabled": True}):
        result = _compiled_debate(captured).invoke(state)
    report_keys = {ref["report"] for ref in result["research_state"]["evidence_refs"]}
    assert "market_report" not in report_keys


# --- Checkpoint signature ---------------------------------------------------


def _bare_graph(tmp_path):
    from tradingagents.graph.propagation import Propagator
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    from tradingagents.memory import TradingMemoryLog

    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"memory_log_path": str(tmp_path / "m.md"), "max_debate_rounds": 1,
                    "max_risk_discuss_rounds": 1}
    graph.memory_log = TradingMemoryLog(graph.config)
    graph.propagator = Propagator()
    graph.selected_analysts = ["market"]
    return graph


@pytest.mark.unit
def test_checkpoint_signature_folds_in_the_research_schema_version(tmp_path):
    """S2-B-1: enhanced runs key the checkpoint on the research schema version."""
    graph = _bare_graph(tmp_path)
    graph.config["research_enabled"] = True
    enhanced = graph._run_signature("stock")
    graph.config["research_enabled"] = False
    disabled = graph._run_signature("stock")
    assert enhanced != disabled
    assert "research_schema=1" in enhanced
    assert "research_schema=" not in disabled


# --- Disabled path ----------------------------------------------------------


@pytest.mark.unit
def test_disabled_path_writes_no_research_state_and_keeps_prompts_inert():
    """S2-B-1: with research_enabled unset, nothing new is written or injected."""
    captured = []
    with run_config({"research_enabled": False}):
        result = _compiled_debate(captured).invoke(_base_state())
    assert not result.get("research_state")
    for prompt in captured:
        assert BRIEF_HEADING not in prompt


@pytest.mark.unit
def test_disabled_path_does_not_require_research_state_key():
    """S2-B-1: omitting research_state is safe when enhanced mode is off."""
    captured = []
    with run_config({"research_enabled": False}):
        _compiled_debate(captured).invoke(_base_state())
    assert len(captured) == 2


# --- Completed openings and opening independence ----------------------------

_BULL_UNIQUE = "BULL_UNIQUE_MARKER_7f3a"
_BEAR_UNIQUE = "BEAR_UNIQUE_MARKER_1c9b"


def _evidence_refs(prompt):
    """The evidence-reference lines of a captured prompt's shared brief, sorted."""
    if BRIEF_HEADING not in prompt:
        return []
    block = prompt.split(BRIEF_HEADING, 1)[1]
    return sorted(
        line.strip()
        for line in block.splitlines()
        if line.strip().startswith("- [")
    )


@pytest.mark.unit
def test_openings_are_tracked_and_recorded_in_history():
    """Each completed turn is tracked in research_state and the audit history."""
    captured = []
    with run_config({"research_enabled": True}):
        result = _compiled_debate(
            captured, bull_text=_BULL_UNIQUE, bear_text=_BEAR_UNIQUE
        ).invoke(_base_state())

    research_state = result["research_state"]
    openings = research_state["openings"]
    assert [o["analyst"] for o in openings] == ["bull", "bear"]
    assert all(o["phase"] == "opening" for o in openings)

    debate = result["investment_debate_state"]
    # A text reply that is not a validated claims envelope leaves no accepted
    # claims, so a neutral summary stands in for it in the audit history; the
    # raw prose never reaches the history.
    assert _BULL_UNIQUE not in debate["history"]
    assert _BEAR_UNIQUE not in debate["history"]
    assert "without any claim that could be accepted" in debate["bull_history"]
    assert "without any claim that could be accepted" in debate["bear_history"]
    # One increment per completed turn: Bull then Bear.
    assert debate["count"] == 2


@pytest.mark.unit
def test_bear_opening_uses_same_evidence_refs_but_not_bulls_answer():
    """Bear's opening carries the shared evidence and none of Bull's answer."""
    captured = []
    with run_config({"research_enabled": True}):
        _compiled_debate(
            captured, bull_text=_BULL_UNIQUE, bear_text=_BEAR_UNIQUE
        ).invoke(_base_state())

    bull_prompt, bear_prompt = captured[0], captured[1]
    assert _BULL_UNIQUE not in bear_prompt
    assert _BULL_UNIQUE not in bear_prompt.split(BRIEF_HEADING, 1)[0]
    # The shared evidence references are identical in both prompts.
    assert _evidence_refs(bull_prompt)
    assert _evidence_refs(bull_prompt) == _evidence_refs(bear_prompt)


@pytest.mark.unit
def test_bear_opening_excludes_bull_response_and_history():
    """Bear's opening omits Bull's current_response and the debate history."""
    captured = []
    with run_config({"research_enabled": True}):
        _compiled_debate(
            captured, bull_text=_BULL_UNIQUE, bear_text=_BEAR_UNIQUE
        ).invoke(_base_state())

    bear_prompt = captured[1]
    assert "Bull Analyst: " + _BULL_UNIQUE not in bear_prompt
    assert f"Bull Analyst: {_BULL_UNIQUE}" not in bear_prompt


@pytest.mark.unit
def test_disabled_path_tracks_no_openings_and_keeps_debate_behavior():
    """Disabled mode writes no research_state and keeps the existing debate flow."""
    captured = []
    with run_config({"research_enabled": False}):
        result = _compiled_debate(
            captured, bull_text=_BULL_UNIQUE, bear_text=_BEAR_UNIQUE
        ).invoke(_base_state())

    assert not result.get("research_state")
    debate = result["investment_debate_state"]
    assert debate["count"] == 2
    # Disabled mode is unchanged: Bull's answer still reaches Bear as usual.
    assert _BULL_UNIQUE in captured[1]


# --- S2-D-1: each researcher's opening is recorded exactly once -------------

_FOLLOWUP_MARKER = "BEAR_FOLLOWUP_MARKER_5d2e"


def _first_brief_id(prompt):
    """The first evidence id rendered in a prompt's shared brief, if any."""
    import re

    match = re.search(r"id=(\S+)", prompt)
    return match.group(1) if match else None


def _claim_reply(prompt, text):
    """A valid claims-envelope text reply citing a real brief id (an opinion)."""
    import json

    evidence_id = _first_brief_id(prompt)
    claim = {"text": text, "kind": "opinion", "priority": "high",
             "evidence_ids": [evidence_id] if evidence_id else []}
    return json.dumps({"claims": [claim]})


def _two_round_debate_llm(captured):
    """Bull and Bear fake models for a two-round (four-turn) debate.

    Both researchers answer through the validated claim path: each reply is a
    valid claims envelope so its accepted text (the unique marker) reaches the
    debate history. Bear's first (opening) answer and its follow-up are distinct.
    """
    def _bull(prompt):
        captured.append(prompt)
        return AIMessage(content=_claim_reply(prompt, _BULL_UNIQUE))

    bull_llm = MagicMock()
    bull_llm.invoke.side_effect = _bull
    bear_calls = {"n": 0}

    def _bear(prompt):
        captured.append(prompt)
        bear_calls["n"] += 1
        text = _BEAR_UNIQUE if bear_calls["n"] == 1 else _FOLLOWUP_MARKER
        return AIMessage(content=_claim_reply(prompt, text))

    bear_llm = MagicMock()
    bear_llm.invoke.side_effect = _bear
    return bull_llm, bear_llm


def _compiled_two_round_debate(captured):
    """Bull -> Bear -> Bull -> Bear using the real debate routing."""
    from tradingagents.graph.conditional_logic import ConditionalLogic

    bull_llm, bear_llm = _two_round_debate_llm(captured)
    logic = ConditionalLogic(max_debate_rounds=2, max_risk_discuss_rounds=1)

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(bull_llm))
    graph.add_node("Bear Researcher", create_bear_researcher(bear_llm))
    graph.add_edge(START, "Bull Researcher")
    graph.add_conditional_edges(
        "Bull Researcher",
        logic.should_continue_debate,
        {"Bull Researcher": "Bull Researcher", "Bear Researcher": "Bear Researcher",
         "Research Manager": END},
    )
    graph.add_conditional_edges(
        "Bear Researcher",
        logic.should_continue_debate,
        {"Bull Researcher": "Bull Researcher", "Bear Researcher": "Bear Researcher",
         "Research Manager": END},
    )
    return graph.compile()


@pytest.mark.unit
def test_each_opening_recorded_once_over_two_rounds():
    """S2-D-1: four completed turns -> exactly two opening records (bull, bear)."""
    captured = []
    with run_config({"research_enabled": True, "research_max_cross_rounds": 1}):
        result = _compiled_two_round_debate(captured).invoke(_base_state())

    debate = result["investment_debate_state"]
    assert debate["count"] == 4
    # Four completed turns in the audit history: two bull, two bear.
    assert debate["history"].count("Bull Analyst: ") == 2
    assert debate["history"].count("Bear Analyst: ") == 2

    openings = result["research_state"]["openings"]
    assert [o["analyst"] for o in openings] == ["bull", "bear"]


@pytest.mark.unit
def test_bear_sees_bull_argument_on_followup_turn():
    """S2-D-1: only the opening is independent; the follow-up sees Bull's case."""
    captured = []
    with run_config({"research_enabled": True, "research_max_cross_rounds": 1}):
        _compiled_two_round_debate(captured).invoke(_base_state())

    assert len(captured) == 4
    bear_opening_prompt = captured[1]
    bear_followup_prompt = captured[3]
    # The opening does not carry Bull's answer; the follow-up does.
    assert _BULL_UNIQUE not in bear_opening_prompt
    assert _BULL_UNIQUE in bear_followup_prompt
