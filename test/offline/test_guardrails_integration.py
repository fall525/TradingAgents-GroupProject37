"""Wiring for analyst_quality: state reducer (REQ-INV-006) and subgraph export (ARCH-EA-001).

REQ-INV-006: ``AgentState.analyst_quality`` declares the ``_merge_analyst_quality``
reducer (``{**left, **right}``, None-safe), so parallel analyst writes never lose
keys; the subgraph output whitelist must also carry the key.

ARCH-EA-001: the wiring is purely additive in ``agents/state.py`` and
``graph/setup.py``.
"""

import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.state import AgentState, _merge_analyst_quality
from tradingagents.graph.analyst_execution import AnalystNodeSpec
from tradingagents.graph.setup import _analyst_graph
from tradingagents.guardrails.render import render_quality_summary
from tradingagents.guardrails.wrap import guard_analyst


@pytest.fixture(autouse=True)
def _no_persist_by_default(monkeypatch):
    """Isolate every test from the real results dir (REQ-FR-008)."""
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    monkeypatch.delenv("GUARDRAILS_PERSIST_DIR", raising=False)


@pytest.mark.unit
def test_agent_state_has_analyst_quality_reducer():
    """REQ-INV-006: the analyst_quality channel declares a merge reducer."""
    annotations = AgentState.__annotations__
    assert "analyst_quality" in annotations
    metadata = getattr(annotations["analyst_quality"], "__metadata__", ())
    assert _merge_analyst_quality in metadata


@pytest.mark.unit
@pytest.mark.parametrize(
    ("left", "right"),
    [
        (None, None),
        (None, {"market": 1}),
        ({"market": 1}, None),
        ({"market": 1}, {"sentiment": 2}),
    ],
)
def test_merge_analyst_quality_merges_and_tolerates_none(left, right):
    """REQ-INV-006: the reducer merges both sides and treats None as empty."""
    merged = _merge_analyst_quality(left, right)
    expected = {**(left or {}), **(right or {})}
    assert merged == expected


@pytest.mark.unit
def test_state_graph_keeps_parallel_analyst_keys():
    """REQ-INV-006: two nodes writing different analyst keys in a graph merge both."""

    def market(state):
        return {"analyst_quality": {"market": {"status": "ok"}}}

    def sentiment(state):
        return {"analyst_quality": {"sentiment": {"status": "partial"}}}

    graph = StateGraph(AgentState)
    graph.add_node("market", market)
    graph.add_node("sentiment", sentiment)
    graph.add_edge(START, "market")
    graph.add_edge("market", "sentiment")
    graph.add_edge("sentiment", END)
    compiled = graph.compile()

    result = compiled.invoke({"messages": [AIMessage(content="start")]})
    assert set(result["analyst_quality"]) == {"market", "sentiment"}


@pytest.mark.unit
def test_analyst_graph_exports_analyst_quality():
    """ARCH-EA-001: the analyst subgraph's output whitelist bubbles analyst_quality."""

    def agent(state):
        return {
            "messages": [AIMessage(content="report")],
            "market_report": "the report",
            "analyst_quality": {"market": {"status": "ok"}},
        }

    spec = AnalystNodeSpec(
        key="market",
        agent_node="Market Analyst",
        report_key="market_report",
        tools=(),
    )
    compiled = _analyst_graph(spec, agent, max_tool_rounds=1)

    result = compiled.invoke({"messages": [AIMessage(content="start")]})
    assert result["market_report"] == "the report"
    assert result["analyst_quality"] == {"market": {"status": "ok"}}


# ---------------------------------------------------------------------------
# guard_analyst wrapper: report preservation, envelope, provenance, findings,
# persistence (REQ-FR-001, REQ-FR-002, REQ-FR-005, REQ-FR-006, REQ-FR-008,
# REQ-INV-001, REQ-INV-003).
# ---------------------------------------------------------------------------

REPORT = "The close_50_sma is firm and the price is $100.00."


def _tool_round(name="get_news", args=None, result="headline text"):
    """An AIMessage with a tool call plus the matching ToolMessage."""
    call_id = f"call-{name}"
    ai = AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args or {"ticker": "NVDA"}, "id": call_id}],
    )
    tool = ToolMessage(content=result, tool_call_id=call_id, name=name)
    return ai, tool


def _state(*messages, ticker="NVDA", trade_date="2025-11-20"):
    return {
        "company_of_interest": ticker,
        "trade_date": trade_date,
        "messages": list(messages) or [AIMessage(content="go")],
    }


@pytest.mark.unit
def test_wrapper_preserves_report_and_builds_envelope():
    """REQ-INV-001/REQ-FR-006: report byte-identical; envelope carries the 12 fields."""

    def node(state):
        return {"news_report": REPORT}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    result = wrapped(_state())

    assert result["news_report"] == REPORT
    envelope = result["analyst_quality"]["news"]
    assert envelope["analyst"] == "news"
    assert envelope["report_md"] == REPORT
    assert envelope["status"] in {"ok", "partial", "missing", "unknown"}
    assert envelope["schema_version"] == "1.0"


@pytest.mark.unit
def test_wrapper_tool_round_passthrough():
    """REQ-FR-006: a tool-calling turn keeps the empty report unchanged."""
    ai, tool = _tool_round()

    def node(state):
        return {"news_report": "", "messages": [ai, tool]}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    result = wrapped(_state())

    assert result["news_report"] == ""
    assert result["messages"] == [ai, tool]


@pytest.mark.unit
def test_wrapper_records_ledger_provenance():
    """REQ-FR-001: a tool_call + matching ToolMessage produce provenance entries."""
    ai, tool = _tool_round(name="get_news", args={"ticker": "NVDA"}, result="headline text")

    def node(state):
        return {"news_report": REPORT, "messages": [ai, tool]}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    envelope = wrapped(_state(ai, tool))["analyst_quality"]["news"]

    provenance = envelope["provenance"]
    assert provenance, "expected provenance entries from the tool round"
    entry = provenance[0]
    assert entry["tool"] == "get_news"
    assert entry["args"] == {"ticker": "NVDA"}
    assert entry["outcome"] == "ok"


@pytest.mark.unit
def test_wrapper_emits_d2_for_undeclared_failure():
    """REQ-FR-002: a failed tool with an undeclared report yields a D-2 error finding."""
    ai, tool = _tool_round(name="get_news", result="DATA_UNAVAILABLE: optional news down")
    undeclared = "The tape is firm and the price is $100.00."

    def node(state):
        return {"news_report": undeclared, "messages": [ai, tool]}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    envelope = wrapped(_state(ai, tool))["analyst_quality"]["news"]

    d2 = [f for f in envelope["findings"] if f["id"] == "D-2"]
    assert d2, "expected a D-2 finding"
    assert d2[0]["severity"] == "error"


@pytest.mark.unit
def test_wrapper_emits_id3_for_hk_yen():
    """REQ-FR-005: a 0700.HK report pricing in yen yields an ID-3 warn finding."""

    def node(state):
        return {"market_report": "The price is ¥350 per share."}

    wrapped = guard_analyst(analyst="market", report_key="market_report", node=node)
    envelope = wrapped(_state(ticker="0700.HK"))["analyst_quality"]["market"]

    id3 = [f for f in envelope["findings"] if f["id"] == "ID-3"]
    assert id3, "expected an ID-3 finding"
    assert id3[0]["severity"] == "warn"


@pytest.mark.unit
def test_wrapper_persists_quality_file(tmp_path, monkeypatch):
    """REQ-FR-008: the envelope is written to {persist}/{ticker}/quality/{analyst}.quality.json."""
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(tmp_path))
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")

    def node(state):
        return {"news_report": REPORT}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    wrapped(_state(ticker="NVDA"))

    path = tmp_path / "NVDA" / "quality" / "news.quality.json"
    assert path.exists()
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["analyst"] == "news"
    assert written["report_md"] == REPORT


@pytest.mark.unit
def test_wrapper_propagates_node_exception():
    """REQ-INV-003: the wrapper does not catch the node's exception."""

    def node(state):
        raise RuntimeError("boom")

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    with pytest.raises(RuntimeError, match="boom"):
        wrapped(_state())


@pytest.mark.unit
def test_wrapper_bare_state_passes_through():
    """A bare state without ticker/trade_date passes through without crashing."""

    def node(state):
        return {"news_report": REPORT}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    result = wrapped({"messages": [AIMessage(content="go")]})
    assert result["news_report"] == REPORT


@pytest.mark.unit
def test_wrapper_records_ledger_from_state_messages():
    """REQ-FR-001: provenance is built from state messages when the result omits them."""
    ai, tool = _tool_round(name="get_news", args={"ticker": "NVDA"}, result="headline text")

    def node(state):
        return {"news_report": REPORT, "messages": [AIMessage(content="report")]}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    result = wrapped(_state(ai, tool))

    envelope = result["analyst_quality"]["news"]
    assert envelope["provenance"], "expected provenance from state messages"


@pytest.mark.unit
def test_wrapper_persists_to_results_dir_when_no_guardrails_dir(tmp_path, monkeypatch):
    """REQ-FR-008: with no GUARDRAILS_PERSIST_DIR, write under TRADINGAGENTS_RESULTS_DIR."""
    monkeypatch.setenv("TRADINGAGENTS_RESULTS_DIR", str(tmp_path))
    monkeypatch.delenv("GUARDRAILS_PERSIST_DIR", raising=False)
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")

    def node(state):
        return {"news_report": REPORT}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    wrapped(_state(ticker="NVDA"))

    assert (tmp_path / "NVDA" / "quality" / "news.quality.json").exists()


# ---------------------------------------------------------------------------
# Factory integration: the analysts' create_*_analyst nodes are wrapped
# (REQ-FR-006, REQ-INV-001). The analyst files themselves are not modified here;
# these tests define the expected end-state once the factories are wired.
# ---------------------------------------------------------------------------

from langchain_core.runnables import RunnableLambda  # noqa: E402

from tradingagents.agents.analysts.fundamentals_analyst import (  # noqa: E402
    create_fundamentals_analyst,
)
from tradingagents.agents.analysts.market_analyst import create_market_analyst  # noqa: E402
from tradingagents.agents.analysts.news_analyst import create_news_analyst  # noqa: E402


class FakeLLM(RunnableLambda):
    """A minimal chat model: bind_tools returns self; invoke returns a report."""

    def __init__(self):
        super().__init__(self._respond)

    @staticmethod
    def _respond(_input):
        return AIMessage(content="Report text")

    def bind_tools(self, tools, **kwargs):
        return self


def _factory_state():
    return {
        "company_of_interest": "NVDA",
        "trade_date": "2025-11-20",
        "asset_type": "stock",
        "messages": [],
    }


@pytest.mark.unit
@pytest.mark.parametrize(
    ("factory", "analyst", "report_key"),
    [
        (create_market_analyst, "market", "market_report"),
        (create_news_analyst, "news", "news_report"),
        (create_fundamentals_analyst, "fundamentals", "fundamentals_report"),
    ],
)
def test_factory_node_reports_and_emits_quality(factory, analyst, report_key):
    """REQ-FR-006/INV-001: a factory node keeps its report and yields an envelope."""
    node = factory(FakeLLM())
    result = node(_factory_state())

    assert result[report_key] == "Report text"
    assert analyst in result["analyst_quality"]
    envelope = result["analyst_quality"][analyst]
    assert envelope["report_md"] == "Report text"


@pytest.mark.unit
def test_sentiment_prefetch_ledger_and_d2(monkeypatch):
    """REQ-FR-001/FR-002: sentiment's prefetched sources become provenance; a failed
    source with an undeclared report yields a D-2 finding and partial status."""
    from unittest.mock import MagicMock, patch

    from tradingagents.agents.analysts import sentiment_analyst as sentiment_module

    monkeypatch.setattr(sentiment_module, "get_news", MagicMock(func=lambda *a, **k: "news body"))
    monkeypatch.setattr(
        sentiment_module, "fetch_stocktwits_messages", lambda *a, **k: "<stocktwits unavailable: HTTPError>"
    )
    monkeypatch.setattr(sentiment_module, "fetch_reddit_posts", lambda *a, **k: "reddit body")
    with patch.object(sentiment_module, "jev_screen", lambda *a, **k: None):
        llm = MagicMock()
        llm.with_structured_output.side_effect = NotImplementedError
        llm.invoke.return_value = AIMessage(content="Sentiment report without declaration")

        node = sentiment_module.create_sentiment_analyst(llm)
        result = node(
            {
                "company_of_interest": "NVDA",
                "trade_date": "2025-11-20",
                "asset_type": "stock",
                "messages": [],
            }
        )

    envelope = result["analyst_quality"]["sentiment"]
    tools = {entry["tool"] for entry in envelope["provenance"]}
    assert {"news", "stocktwits", "reddit"} <= tools
    stocktwits = [e for e in envelope["provenance"] if e["tool"] == "stocktwits"]
    assert stocktwits and stocktwits[0]["outcome"] == "unavailable_placeholder"
    assert envelope["coverage"]["sources"]["stocktwits"] == "unavailable_placeholder"
    assert envelope["status"] == "partial"
    assert any(f["id"] == "D-2" for f in envelope["findings"])


# ---------------------------------------------------------------------------
# REQ-INV-005 (stable, read-only keys) and REQ-INV-006 (parallel merge).
# ---------------------------------------------------------------------------

ALLOWED_KEYS = {"market", "sentiment", "news", "fundamentals"}


@pytest.mark.unit
def test_quality_keys_are_stable_and_read_only():
    """REQ-INV-005: social maps to sentiment; keys are allowed; render does not mutate."""

    def node(state):
        return {"sentiment_report": REPORT}

    wrapped = guard_analyst(analyst="social", report_key="sentiment_report", node=node)
    result = wrapped(_state())

    quality = result["analyst_quality"]
    assert "sentiment" in quality
    assert set(quality) <= ALLOWED_KEYS

    import copy

    frozen = copy.deepcopy(quality)
    render_quality_summary(result)
    assert result["analyst_quality"] == frozen


@pytest.mark.unit
def test_four_analyst_writes_keep_all_keys():
    """REQ-INV-006: four parallel-style writes all survive the reducer."""

    def writer(key):
        def node(state):
            return {"analyst_quality": {key: {"status": "ok"}}}

        return node

    graph = StateGraph(AgentState)
    for key in ("market", "sentiment", "news", "fundamentals"):
        graph.add_node(key, writer(key))
        graph.add_edge(START, key)
        graph.add_edge(key, END)
    compiled = graph.compile()

    result = compiled.invoke({"messages": [AIMessage(content="go")]})
    assert set(result["analyst_quality"]) == ALLOWED_KEYS


@pytest.mark.unit
def test_render_does_not_mutate_quality():
    """REQ-INV-005: render reads but never mutates the analyst_quality mapping."""

    import copy

    state = {
        "analyst_quality": {
            "market": {
                "analyst": "market",
                "status": "ok",
                "findings": [{"id": "D-2", "severity": "warn", "message": "m", "evidence": "e"}],
            },
            "news": {"analyst": "news", "status": "missing", "findings": []},
        }
    }
    frozen = copy.deepcopy(state["analyst_quality"])
    render_quality_summary(state)
    assert state["analyst_quality"] == frozen


@pytest.mark.unit
def test_checker_crash_is_fail_open(monkeypatch):
    """P-AN-5: a crashing checker is caught and recorded as an info CHECK-ERROR finding."""
    import tradingagents.guardrails.wrap as wrap_module

    def boom(*args, **kwargs):
        raise RuntimeError("checker bug")

    monkeypatch.setattr(wrap_module, "run_checks", boom)

    def node(state):
        return {"news_report": REPORT}

    wrapped = wrap_module.guard_analyst(
        analyst="news", report_key="news_report", node=node
    )
    result = wrapped(_state())

    assert result["news_report"] == REPORT
    assert "analyst_quality" in result
    findings = result["analyst_quality"]["news"]["findings"]
    check_errors = [f for f in findings if f["id"] == "CHECK-ERROR"]
    assert check_errors, "expected a CHECK-ERROR finding"
    assert check_errors[0]["severity"] == "info"


# ---------------------------------------------------------------------------
# Interface alignment: envelope metadata, evidence builder, D-4 via snapshot/news,
# public helpers, prefetch windows.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wrapper_populates_envelope_metadata():
    """REQ-FR-006: claims/coverage/metrics describe the analysis inputs."""
    ai, tool = _tool_round(name="get_news", args={"ticker": "NVDA"})

    def node(state):
        return {"news_report": REPORT, "messages": [ai, tool]}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    envelope = wrapped(_state(ai, tool))["analyst_quality"]["news"]

    assert envelope["claims"]["analyzed_symbol"] == "NVDA"
    assert envelope["coverage"]["dimensions"]["get_news"] == "ok"
    assert envelope["metrics"]["tool_calls"] == 1


@pytest.mark.unit
def test_evidence_builds_snapshot_and_news():
    """REQ-FR-004: build_evidence parses snapshot and news tool messages."""
    from tradingagents.guardrails.evidence import build_evidence

    snapshot = ToolMessage(
        content="| Field | Value |\n| Close | 100.5 |\n| 2026-01-08 | 99.5 |",
        tool_call_id="call-1",
        name="get_verified_market_snapshot",
    )
    news = ToolMessage(
        content="### Real headline (source: X)\nSummary.",
        tool_call_id="call-2",
        name="get_news",
    )
    evidence = build_evidence([snapshot, news])

    assert evidence["snapshot"]["close"] == 100.5
    assert any("Real headline" in item for item in evidence["news"])


@pytest.mark.unit
def test_wrapper_d4_price_uses_snapshot():
    """REQ-FR-004: a price claim far from the snapshot is flagged (D-4)."""
    ai = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_verified_market_snapshot",
                "args": {"symbol": "NVDA"},
                "id": "call-snap",
            }
        ],
    )
    tool = ToolMessage(content="| Close | 100.0 |", tool_call_id="call-snap", name="get_verified_market_snapshot")

    def node(state):
        return {"market_report": "The stock closed at 105.00.", "messages": [ai, tool]}

    wrapped = guard_analyst(analyst="market", report_key="market_report", node=node)
    envelope = wrapped(_state(ai, tool))["analyst_quality"]["market"]

    assert any(f["id"] == "D-4" for f in envelope["findings"])


@pytest.mark.unit
def test_wrapper_d4_headline_uses_news():
    """REQ-FR-004: a quoted headline absent from fetched news is flagged (D-4)."""
    ai = AIMessage(
        content="",
        tool_calls=[{"name": "get_news", "args": {"ticker": "NVDA"}, "id": "call-news"}],
    )
    tool = ToolMessage(
        content="### Real headline (source: X)", tool_call_id="call-news", name="get_news"
    )

    def node(state):
        return {
            "news_report": 'Headlines claimed "Fabricated different headline".',
            "messages": [ai, tool],
        }

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    envelope = wrapped(_state(ai, tool))["analyst_quality"]["news"]

    assert any(f["id"] == "D-4" for f in envelope["findings"])


@pytest.mark.unit
def test_public_quality_helpers(tmp_path):
    """REQ-FR-007: public get_quality / write_quality_summary helpers."""
    from tradingagents.guardrails import get_quality, write_quality_summary

    quality = {"market": {"status": "warn"}}
    assert get_quality({"analyst_quality": quality}) == quality

    path = write_quality_summary(quality, tmp_path / "summary.md")
    assert "Analyst" in path.read_text(encoding="utf-8")


@pytest.mark.unit
def test_record_prefetch_window():
    """REQ-FR-001: prefetch args carry the analysis window."""
    from tradingagents.guardrails import record_prefetch, reset
    from tradingagents.guardrails.ledger import consume_prefetch

    reset()
    record_prefetch("sentiment", "news", "ok", window=("2025-11-13", "2025-11-20"))
    entries = consume_prefetch("sentiment")

    assert entries
    assert entries[0]["args"]["window"] == ["2025-11-13", "2025-11-20"]


@pytest.mark.unit
def test_sentiment_prefetch_news_feeds_d4(monkeypatch):
    """REQ-FR-004: sentiment's prefetched news becomes D-4 evidence for quoted headlines."""
    from unittest.mock import MagicMock, patch

    from tradingagents.agents.analysts import sentiment_analyst as sentiment_module

    monkeypatch.setattr(sentiment_module, "get_news", MagicMock(func=lambda *a, **k: "### Real headline (source: X)\nSummary"))
    monkeypatch.setattr(sentiment_module, "fetch_stocktwits_messages", lambda *a, **k: "ok bod st")
    monkeypatch.setattr(sentiment_module, "fetch_reddit_posts", lambda *a, **k: "ok body reddit")
    with patch.object(sentiment_module, "jev_screen", lambda *a, **k: None):
        llm = MagicMock()
        llm.with_structured_output.side_effect = NotImplementedError
        llm.invoke.return_value = AIMessage(
            content='Headlines claimed "Fabricated different headline".'
        )

        node = sentiment_module.create_sentiment_analyst(llm)
        result = node(
            {
                "company_of_interest": "NVDA",
                "trade_date": "2025-11-20",
                "asset_type": "stock",
                "messages": [],
            }
        )

    envelope = result["analyst_quality"]["sentiment"]
    assert any(f["id"] == "D-4" for f in envelope["findings"])
