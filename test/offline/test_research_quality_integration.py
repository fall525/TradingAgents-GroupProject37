"""Stage 2 integration: Bull, Bear, Manager consume real Stage 1 quality envelopes.

Every quality envelope here is produced by the actual Stage 1 ``guard_analyst``
wrapper over fixed inputs, so status, findings and coverage are genuine Stage 1
outputs and are asserted as such — never overridden by hand:

- ``market``  -> ``ok`` (an indicator fetched, report cites it)
- ``sentiment`` -> ``partial`` / ``missing`` (via the prefetch ledger API)
- ``news``    -> ``ok``
- ``fundamentals`` -> ``ok`` but with a real ``D-4`` error (cites an indicator
  that was never fetched)

The pipeline is threaded the way the graph threads it: the Bull's actual output
becomes the Bear's ``current_response``, and the Bear's actual output becomes the
Research Manager's ``history``. We capture every prompt and assert:

- the D-4-error report is excluded from both researchers' evidence;
- the Manager receives the report-level error and the partial-data limitation;
- absent ``analyst_quality`` makes the enhanced Manager prompt mark reports
  unknown/unverified;
- the upstream ``analyst_quality`` object is unchanged;
- the existing Trader entry point receives exactly the Manager's
  ``investment_plan`` string with its original three headings, for both a normal
  plan and a programmatic Hold (Trader is a read-only dependency; the assertion
  ends at plan receipt).

Quality file persistence is disabled (``GUARDRAILS_PERSIST=false``), and no
network is used. Requirement references: REQ-FR-004, REQ-INV-005, REQ-INV-007.
"""

from __future__ import annotations

import copy
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan
from tradingagents.agents.trader.trader import create_trader
from tradingagents.dataflows.config import run_config
from tradingagents.guardrails import ledger
from tradingagents.guardrails.wrap import guard_analyst

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": "The RSI is 55; momentum is constructive.",
    "sentiment_report": "Retail chatter is mixed; reddit unavailable, stocktwits present.",
    "news_report": "Headlines focus on the Fed holding rates steady.",
    "fundamentals_report": "The boll_ub sits at 120, so fundamentals look stretched.",
}


# --- Real Stage 1 envelopes from fixed inputs ------------------------------


def _tool_round(name, args, result):
    call_id = f"call-{name}"
    ai = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])
    tool = ToolMessage(content=result, tool_call_id=call_id, name=name)
    return ai, tool


def _analyst_state(messages):
    return {
        "company_of_interest": "NVDA",
        "trade_date": TRADE_DATE,
        "messages": list(messages),
    }


def _run_stage1(analyst, report_key, report, messages):
    """Wrap a fixed analyst node with the real Stage 1 wrapper and return its envelope."""

    def node(_state):
        return {report_key: report}

    quality_key = "sentiment" if analyst == "social" else analyst
    wrapped = guard_analyst(analyst=analyst, report_key=report_key, node=node)
    result = wrapped(_analyst_state(messages))
    return result["analyst_quality"][quality_key]


def _sentiment_envelope(report, sources):
    """Build a sentiment envelope via the prefetch ledger API + real wrapper.

    ``sources`` is a list of ``(name, block)`` prefetched records. The prefetch
    outcomes decide the status: all ok -> ok, some failed -> partial, all
    failed -> missing.
    """
    ledger.reset()
    try:
        for name, block in sources:
            ledger.record_prefetch("sentiment", name, block)
        return _run_stage1("sentiment", "sentiment_report", report, [AIMessage(content="")])
    finally:
        ledger.reset()


def _build_quality(sentiment_sources):
    """Genuine analyst_quality produced by Stage 1, with sentiment from sources."""
    market = _run_stage1(
        "market",
        "market_report",
        REPORTS["market_report"],
        list(_tool_round("get_indicators", {"indicator": "rsi", "symbol": "NVDA"}, "rsi: 55")),
    )
    sentiment = _sentiment_envelope(REPORTS["sentiment_report"], sentiment_sources)
    news = _run_stage1(
        "news",
        "news_report",
        REPORTS["news_report"],
        list(_tool_round("get_news", {"ticker": "NVDA"}, "### Fed holds rates")),
    )
    fundamentals = _run_stage1(
        "fundamentals",
        "fundamentals_report",
        REPORTS["fundamentals_report"],
        list(_tool_round("get_indicators", {"indicator": "macd", "symbol": "NVDA"}, "macd: 1.2")),
    )
    return {
        "market": market,
        "sentiment": sentiment,
        "news": news,
        "fundamentals": fundamentals,
    }


_PARTIAL_SOURCES = [
    ("stocktwits", "raw chatter text"),
    ("reddit", "<Reddit unavailable: blocked>"),
]
_OK_SOURCES = [
    ("stocktwits", "raw chatter text"),
    ("reddit", "reddit posts text"),
]
_MISSING_SOURCES = [
    ("stocktwits", "<stocktwits unavailable: blocked>"),
    ("reddit", "<Reddit unavailable: blocked>"),
]


def _base_state(quality):
    state = {
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **REPORTS,
        "investment_debate_state": {
            "history": "",
            "bull_history": "",
            "bear_history": "",
            "current_response": "",
            "count": 0,
        },
    }
    if quality is not None:
        state["analyst_quality"] = quality
    return state


# --- Fake LLM that records every prompt ------------------------------------


def _fake_llm(plan=None, text="argument", captured=None):
    """Structured route returns ``plan``; text route returns ``text``.

    With no ``plan`` the model has no native structured output, so binding the
    schema raises ``NotImplementedError`` (unsupported before invocation) and
    the caller takes the text route. Every (route, prompt) is appended to
    ``captured``.
    """
    captured = captured if captured is not None else []
    llm = MagicMock()

    def _structured(prompt):
        captured.append(("structured", prompt))
        return plan

    def _text(prompt):
        captured.append(("text", prompt))
        return MagicMock(content=text)

    if plan is None:
        llm.with_structured_output.side_effect = NotImplementedError
    else:
        llm.with_structured_output.return_value = MagicMock(invoke=_structured)
    llm.invoke.side_effect = _text
    return llm, captured


def _normal_plan():
    return ResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="Growth and momentum dominate the bear's valuation concern.",
        strategic_actions="Scale in over two weeks to a standard allocation.",
    )


def _run_pipeline(state, manager_plan):
    """Bull -> Bear -> Manager, threading each real output to the next node.

    Returns the captured prompt lists for bull, bear and manager, plus the
    Manager result and the state actually handed on.
    """
    bull_llm, bull_prompts = _fake_llm(text="Bull argument: growth dominates.")
    bear_llm, bear_prompts = _fake_llm(text="Bear argument: valuation is stretched.")
    manager_llm, manager_prompts = _fake_llm(plan=manager_plan)

    bull_out = create_bull_researcher(bull_llm)(state)
    # Thread the complete node update (debate state *and* research_state), the
    # way the compiled graph merges each node's returned keys into the state.
    state_after_bull = {**state, **bull_out}

    bear_out = create_bear_researcher(bear_llm)(state_after_bull)
    state_after_bear = {**state_after_bull, **bear_out}

    manager_out = create_research_manager(manager_llm)(state_after_bear)
    return {
        "bull_prompts": bull_prompts,
        "bear_prompts": bear_prompts,
        "manager_prompts": manager_prompts,
        "manager_out": manager_out,
        "bear_state": state_after_bear,
        "bull_out": bull_out,
        "bear_out": bear_out,
    }


def _capture_trader_input(state, plan_text):
    """Run the real Trader entry point, capturing the input it receives.

    Trader is a read-only dependency: its own model is a stub, and the assertion
    is on what the entry point receives (the plan string), not on its output.
    """
    received = {}
    trader_llm = MagicMock()
    trader_llm.with_structured_output.side_effect = NotImplementedError

    def _invoke(messages):
        received["messages"] = messages
        return MagicMock(content="FINAL TRANSACTION PROPOSAL: **BUY**")

    trader_llm.invoke.side_effect = _invoke
    create_trader(trader_llm)({**state, "investment_plan": plan_text})
    return received["messages"]


def _trader_user_content(messages):
    """The user message content the Trader assembled (list of role/content dicts)."""
    return " ".join(m["content"] for m in messages if m["role"] == "user")


# --- Tests -----------------------------------------------------------------


@pytest.mark.unit
def test_stage1_statuses_are_genuine(monkeypatch):
    """Assert Stage 1 itself returns ok/partial/missing from fixed inputs."""
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    with run_config({"research_enabled": True}):
        partial = _build_quality(_PARTIAL_SOURCES)
        ok = _build_quality(_OK_SOURCES)
        missing = _build_quality(_MISSING_SOURCES)

    assert partial["market"]["status"] == "ok"
    assert ok["sentiment"]["status"] == "ok"
    assert partial["sentiment"]["status"] == "partial"
    assert missing["sentiment"]["status"] == "missing"
    assert partial["news"]["status"] == "ok"
    assert partial["fundamentals"]["status"] == "ok"
    assert any(
        f["id"] == "D-4" and f["severity"] == "error"
        for f in partial["fundamentals"]["findings"]
    )
    # Coverage is what Stage 1 derived; not overridden by the test.
    assert partial["sentiment"]["coverage"]["sources"]["reddit"] == "unavailable_placeholder"


@pytest.mark.unit
def test_d4_error_excluded_from_researchers_and_manager_sees_error_and_partial(monkeypatch):
    """A real D-4 error report is excluded; Manager sees error + partial limitation.

    Bull runs first; Bear's opening is assembled from the shared brief (opening
    independence, so Bull's opening does not reach Bear); the Bear's actual
    output is passed to the Manager. The upstream analyst_quality object must be
    unchanged after the run.
    """
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    with run_config({"research_enabled": True}):
        quality = _build_quality(_PARTIAL_SOURCES)
        state = _base_state(quality)
        before = copy.deepcopy(state["analyst_quality"])
        run = _run_pipeline(state, _normal_plan())

    excluded_body = REPORTS["fundamentals_report"]

    # The D-4 error report body is absent from both researchers' evidence.
    for route_prompts in (run["bull_prompts"], run["bear_prompts"]):
        prompt = route_prompts[0][1]
        assert excluded_body not in prompt
        assert "excluded" in prompt.lower()

    # Bear's opening is assembled from the shared brief (opening independence):
    # Bull's opening must not reach Bear. Text replies with no accepted claims
    # are replaced by a neutral summary, which is what the Manager receives in
    # its history; the raw prose never reaches it.
    bear_prompt = run["bear_prompts"][0][1]
    assert "Bull Analyst: Bull argument: growth dominates." not in bear_prompt
    manager_prompt = run["manager_prompts"][0][1]
    assert "Bear Analyst: Bear argument: valuation is stretched." not in manager_prompt
    assert "without any claim that could be accepted" in manager_prompt

    low = manager_prompt.lower()
    assert "excluded" in low and "fundamentals" in low
    assert "partial" in low and "sentiment" in low
    assert "support a direction on its own" in low
    assert manager_prompt.count("Data Quality Summary") == 1

    # Upstream quality object unchanged.
    assert state["analyst_quality"] == before


@pytest.mark.unit
def test_absent_quality_marks_manager_unknown(monkeypatch):
    """With no analyst_quality, the enhanced Manager prompt marks reports unknown."""
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    with run_config({"research_enabled": True}):
        state = _base_state(None)  # no analyst_quality key
        run = _run_pipeline(state, _normal_plan())

    manager_prompt = run["manager_prompts"][0][1].lower()
    assert "unknown" in manager_prompt or "unverified" in manager_prompt
    assert "not healthy" in manager_prompt


@pytest.mark.unit
def test_trader_receives_exact_plan_for_normal_and_hold(monkeypatch):
    """The Trader entry point receives the Manager's exact plan string, both cases.

    Trader is a read-only dependency; the assertion ends at plan receipt (the
    three original headings are present in the captured input).
    """
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")

    # Normal plan.
    with run_config({"research_enabled": True}):
        quality = _build_quality(_PARTIAL_SOURCES)
        state = _base_state(quality)
        normal = _run_pipeline(state, _normal_plan())
    normal_plan = normal["manager_out"]["investment_plan"]
    for heading in ("**Recommendation**:", "**Rationale**:", "**Strategic Actions**:"):
        assert heading in normal_plan
    received = _trader_user_content(_capture_trader_input(normal["bear_state"], normal_plan))
    assert f"Proposed Investment Plan:\n{normal_plan}" in received

    # Programmatic Hold: the structured route returns blank content on both calls.
    blank = ResearchPlan(
        recommendation=PortfolioRating.BUY, rationale="", strategic_actions=""
    )
    with run_config({"research_enabled": True}):
        state = _base_state(_build_quality(_PARTIAL_SOURCES))
        hold = _run_pipeline(state, blank)
    hold_plan = hold["manager_out"]["investment_plan"]
    assert "**Recommendation**: Hold" in hold_plan
    for heading in ("**Recommendation**:", "**Rationale**:", "**Strategic Actions**:"):
        assert heading in hold_plan
    received = _trader_user_content(_capture_trader_input(hold["bear_state"], hold_plan))
    assert f"Proposed Investment Plan:\n{hold_plan}" in received
