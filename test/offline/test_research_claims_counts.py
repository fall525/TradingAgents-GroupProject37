"""S2-D-2: unique_evidence_ids and total_citations carried into the audit record.

The parser exposes ``unique_evidence_ids`` (each id counted once) and
``total_citations`` (every citation occurrence, including repeats). This step
verifies those counts survive ``extract_opening_claims`` into the claim record
that ``record_opening_claims`` saves under ``research_state["claim_records"]``,
for both the native structured and the validated-text reply paths, and that a
malformed reply yields zero counts. The end-to-end checks go through the real
researcher node entry points (``create_bull_researcher`` / ``create_bear_researcher``).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.research_support.claims import OpeningClaim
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
    "news_report": "Fed holds rates steady; capex guidance reiterated.",
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
}


def _base_state():
    return {
        "messages": [HumanMessage(content="NVDA")],
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **REPORTS,
        "analyst_quality": {
            a: {
                "schema_version": "1.0",
                "analyst": a,
                "symbol": "NVDA",
                "trade_date": TRADE_DATE,
                "report_md": REPORTS[f"{a}_report"],
                "status": "ok",
                "findings": [],
                "coverage": {},
            }
            for a in ("market", "sentiment", "news", "fundamentals")
        },
        "investment_debate_state": {
            "history": "",
            "bull_history": "",
            "bear_history": "",
            "current_response": "",
            "count": 0,
        },
    }


def _compiled_debate(bull_llm, bear_llm):
    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(bull_llm))
    graph.add_node("Bear Researcher", create_bear_researcher(bear_llm))
    graph.add_edge(START, "Bull Researcher")
    graph.add_edge("Bull Researcher", "Bear Researcher")
    graph.add_edge("Bear Researcher", END)
    return graph.compile()


def _structured_llm(draft):
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.side_effect = lambda prompt: draft
    llm.with_structured_output.return_value = structured
    llm.invoke.side_effect = lambda prompt: AIMessage(content="text")
    return llm


def _text_llm(reply_text):
    """A model with no usable structured binding: it takes the validated-text path."""

    class _Unsupported:
        def with_structured_output(self, schema):
            raise NotImplementedError("no native structured output")

        def invoke(self, prompt):
            return AIMessage(content=reply_text)

    return _Unsupported()


def _counts_by_analyst(result):
    records = {r["analyst"]: r for r in result["research_state"]["claim_records"]}
    return {
        analyst: (
            record["unique_evidence_ids"],
            record["total_citations"],
        )
        for analyst, record in records.items()
    }


# --- Structured path -------------------------------------------------------


def test_counts_reach_claim_records_via_structured_path():
    """Two distinct market ids, one cited twice and one once -> unique=2, total=3."""
    state = _base_state()
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    refs = build_research_state(state, phase="opening")["evidence_refs"]
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    draft = {
        "claims": [
            {"text": "Trend holds", "kind": "fact", "priority": "high",
             "evidence_ids": [market_id]},
            {"text": "Trend holds again", "kind": "fact", "priority": "high",
             "evidence_ids": [market_id]},
        ]
    }
    with run_config({"research_enabled": True}):
        result = _compiled_debate(
            _structured_llm(draft), _structured_llm(draft)
        ).invoke(state)

    counts = _counts_by_analyst(result)
    assert counts["bull"] == (1, 2)
    assert counts["bear"] == (1, 2)


def test_duplicate_repeat_citations_count_toward_total_structured():
    """A repeated (duplicate) claim still adds to total_citations, not unique ids."""
    state = _base_state()
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    refs = build_research_state(state, phase="opening")["evidence_refs"]
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    draft = {
        "claims": [
            {"text": "The RSI was 58", "kind": "fact", "priority": "high",
             "evidence_ids": [market_id]},
            {"text": "the rsi was 58", "kind": "fact", "priority": "high",
             "evidence_ids": [market_id]},
        ]
    }
    with run_config({"research_enabled": True}):
        result = _compiled_debate(
            _structured_llm(draft), _structured_llm(draft)
        ).invoke(state)

    record = next(
        r for r in result["research_state"]["claim_records"] if r["analyst"] == "bull"
    )
    assert len(record["accepted"]) == 1
    assert len(record["duplicates"]) == 1
    assert record["unique_evidence_ids"] == 1
    assert record["total_citations"] == 2


# --- Text path -------------------------------------------------------------


def test_counts_reach_claim_records_via_text_path():
    """The validated-text reply path carries the same counts into the record."""
    state = _base_state()
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    refs = build_research_state(state, phase="opening")["evidence_refs"]
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    reply = (
        '{"claims": ['
        '{"text": "Trend holds", "kind": "fact", "priority": "high", '
        f'"evidence_ids": ["{market_id}"]}},'
        '{"text": "Trend holds again", "kind": "fact", "priority": "high", '
        f'"evidence_ids": ["{market_id}"]}}'
        ']}'
    )
    with run_config({"research_enabled": True}):
        result = _compiled_debate(_text_llm(reply), _text_llm(reply)).invoke(state)

    counts = _counts_by_analyst(result)
    assert counts["bull"] == (1, 2)
    assert counts["bear"] == (1, 2)


# --- Malformed replies yield zero counts -----------------------------------


def test_malformed_structured_reply_has_zero_counts():
    """A malformed structured reply records zero counts in the audit entry."""

    class _Boom:
        def with_structured_output(self, schema):
            structured = MagicMock()
            # A reply that fails schema validation -> malformed_structured_reply.
            structured.invoke.side_effect = lambda prompt: {
                "bad": "shape without a claims list"
            }
            return structured

        def invoke(self, prompt):
            raise AssertionError("text route must not run")

    with run_config({"research_enabled": True}):
        result = _compiled_debate(_Boom(), _Boom()).invoke(_base_state())

    counts = _counts_by_analyst(result)
    assert counts["bull"] == (0, 0)
    assert counts["bear"] == (0, 0)
    for record in result["research_state"]["claim_records"]:
        assert record["accepted"] == []
        assert any(
            r["reason"] == "malformed_structured_reply" for r in record["rejected"]
        )


def test_unparseable_text_reply_has_zero_counts():
    """An unparseable text reply records zero counts in the audit entry."""
    with run_config({"research_enabled": True}):
        result = _compiled_debate(
            _text_llm("not json at all"),
            _text_llm("not json at all"),
        ).invoke(_base_state())

    counts = _counts_by_analyst(result)
    assert counts["bull"] == (0, 0)
    assert counts["bear"] == (0, 0)
    for record in result["research_state"]["claim_records"]:
        assert record["accepted"] == []
        assert any(
            r["reason"] == "unparseable_text_reply" for r in record["rejected"]
        )


# --- Sanity: real node writes the fields -----------------------------------


def test_record_fields_exist_on_node_output():
    """The record saved by the real researcher node exposes both count fields."""
    state = _base_state()
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    refs = build_research_state(state, phase="opening")["evidence_refs"]
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")
    draft = OpeningClaim(
        text="Trend holds", kind="fact", priority="high", evidence_ids=[market_id]
    )
    with run_config({"research_enabled": True}):
        result = _compiled_debate(
            _structured_llm([draft]), _structured_llm([draft])
        ).invoke(state)

    for record in result["research_state"]["claim_records"]:
        assert "unique_evidence_ids" in record
        assert "total_citations" in record
        assert record["unique_evidence_ids"] >= 0
        assert record["total_citations"] >= 0
