"""Stage 1 envelope identity and research-brief reuse validation (S2-Q-2, S2-B-1).

Two related controls live here:

1. Before a report becomes research evidence, its Stage 1 envelope is validated
   against the current state: schema version ``1.0``, the canonical analyst
   name, the exact company symbol, the exact trade date and a byte-equivalent
   ``report_md`` copy (S2-Q-2). Absent or malformed metadata is treated as
   unverified (never healthy) and excluded from evidence; an explicit identity
   mismatch excludes the report outright. A readable ``error`` finding keeps
   precedence over both: it still excludes the report regardless of the metadata
   order.

2. When a research brief (``research_state``) is reused, its ticker, trade date,
   report snapshot (``snapshot_id``) and the current eligibility of every stored
   evidence reference are re-verified against the live state (S2-B-1). An
   incompatible snapshot is rejected through the Stage 2 state-contract error
   path (a ``ValueError``) before the brief is used or a model is called. This is
   checked at both enhanced node entry points (Bull and Bear), so a checkpoint
   resume that lands directly on Bear is covered too.

Quality is always read from the original ``analyst_quality`` channel; nothing
here rewrites the producer envelopes or the report text.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from tradingagents.agents.research_support.quality import (
    evaluate_analyst_quality,
    evaluate_analyst_report,
)
from tradingagents.agents.research_support.research_state import (
    build_research_state,
    validate_research_state,
)
from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.dataflows.config import run_config

TRADE_DATE = "2026-01-09"
SYMBOL = "NVDA"

REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. "
        "Momentum is constructive. (2026-01-05) The trend held all week."
    ),
    "sentiment_report": "Retail chatter is mixed. (2026-01-07) Sentiment cooled.",
    "news_report": "Fed holds rates and guidance was unchanged. (2026-01-08) Steady.",
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
}


def _valid_envelope(analyst, report_key):
    """A real, identity-complete Stage 1 envelope for the current state."""
    return {
        "schema_version": "1.0",
        "analyst": analyst,
        "symbol": SYMBOL,
        "trade_date": TRADE_DATE,
        "report_md": REPORTS[report_key],
        "status": "ok",
        "findings": [],
        "coverage": {},
    }


def _quality():
    return {
        analyst: _valid_envelope(analyst, f"{analyst}_report")
        for analyst in ("market", "sentiment", "news", "fundamentals")
    }


def _state(**overrides):
    state = {
        "messages": [HumanMessage(content=SYMBOL)],
        "company_of_interest": SYMBOL,
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": f"The instrument to analyze is `{SYMBOL}`.",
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
    state.update(overrides)
    return state


# --- 1. Envelope identity validation before accepting evidence ---------------


@pytest.mark.unit
def test_valid_real_envelope_is_accepted_as_evidence():
    """A complete identity-matching envelope is usable evidence."""
    entry = evaluate_analyst_report(
        _valid_envelope("market", "market_report"),
        REPORTS["market_report"],
        "market",
        symbol=SYMBOL,
        trade_date=TRADE_DATE,
    )
    assert entry["decision"] == "evidence"


@pytest.mark.unit
def test_missing_metadata_is_unverified_not_evidence():
    """Absent quality metadata is unverified, never healthy evidence."""
    entry = evaluate_analyst_report(
        None, REPORTS["market_report"], "market", symbol=SYMBOL, trade_date=TRADE_DATE
    )
    assert entry["decision"] == "unverified"


@pytest.mark.unit
@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("analyst", "sentiment"),
        ("symbol", "AAPL"),
        ("trade_date", "2025-12-31"),
        ("report_md", "A different report body."),
    ],
)
def test_explicit_identity_mismatch_excludes_the_report(field, value):
    """A wrong schema/analyst/symbol/date/report copy excludes the report."""
    envelope = _valid_envelope("market", "market_report")
    envelope[field] = value
    entry = evaluate_analyst_report(
        envelope,
        REPORTS["market_report"],
        "market",
        symbol=SYMBOL,
        trade_date=TRADE_DATE,
    )
    assert entry["decision"] == "excluded"


@pytest.mark.unit
def test_wrong_report_copy_is_excluded():
    """A report whose body changed after its envelope was produced is excluded."""
    entry = evaluate_analyst_report(
        _valid_envelope("market", "market_report"),
        REPORTS["market_report"] + " An appended sentence.",
        "market",
        symbol=SYMBOL,
        trade_date=TRADE_DATE,
    )
    assert entry["decision"] == "excluded"


@pytest.mark.unit
def test_readable_error_finding_keeps_precedence_over_identity_state():
    """A readable error finding still excludes, even with other metadata issues."""
    envelope = _valid_envelope("market", "market_report")
    envelope["symbol"] = "AAPL"  # identity mismatch alongside a readable error
    envelope["findings"] = [{"id": "D-2", "severity": "error", "message": "x"}]
    entry = evaluate_analyst_report(
        envelope,
        REPORTS["market_report"],
        "market",
        symbol=SYMBOL,
        trade_date=TRADE_DATE,
    )
    assert entry["decision"] == "excluded"


@pytest.mark.unit
def test_quality_threads_symbol_and_date_into_each_row():
    """evaluate_analyst_quality applies identity checks to every canonical row."""
    quality = _quality()
    quality["news"]["trade_date"] = "2020-01-01"
    results = {
        r["analyst"]: r["decision"]
        for r in evaluate_analyst_quality(
            quality, REPORTS, symbol=SYMBOL, trade_date=TRADE_DATE
        )
    }
    assert results["news"] == "excluded"
    assert results["market"] == "evidence"


# --- 2. Research-brief reuse validation --------------------------------------


def _fresh_snapshot():
    return build_research_state(_state())


@pytest.mark.unit
def test_fresh_snapshot_validates_against_current_state():
    """A freshly built snapshot is compatible with the state it came from."""
    state = _state()
    snapshot = build_research_state(state)
    assert validate_research_state(state, snapshot) is not None


@pytest.mark.unit
def test_reused_snapshot_rejects_changed_ticker():
    snapshot = _fresh_snapshot()
    changed = _state(company_of_interest="AAPL")
    with pytest.raises(ValueError, match="ticker"):
        validate_research_state(changed, snapshot)


@pytest.mark.unit
def test_reused_snapshot_rejects_changed_trade_date():
    snapshot = _fresh_snapshot()
    changed = _state(trade_date="2026-01-10")
    with pytest.raises(ValueError, match="date"):
        validate_research_state(changed, snapshot)


@pytest.mark.unit
def test_reused_snapshot_rejects_changed_report_snapshot():
    snapshot = _fresh_snapshot()
    changed = _state(news_report=REPORTS["news_report"] + " A new headline.")
    with pytest.raises(ValueError, match="snapshot"):
        validate_research_state(changed, snapshot)


@pytest.mark.unit
def test_reused_snapshot_rejects_reference_whose_report_now_has_an_error():
    """A saved evidence reference is ineligible once its report has an error finding."""
    snapshot = _fresh_snapshot()
    assert any(ref["report"] == "market_report" for ref in snapshot["evidence_refs"])
    # Same reports, but the market analyst now reports a report-level error.
    changed = _state()
    changed["analyst_quality"] = {
        **_quality(),
        "market": {
            **_valid_envelope("market", "market_report"),
            "findings": [{"id": "D-2", "severity": "error", "message": "x"}],
        },
    }
    with pytest.raises(ValueError, match="evidence"):
        validate_research_state(changed, snapshot)


@pytest.mark.unit
def test_reused_snapshot_rejects_top_level_and_shared_brief_ref_disagreement():
    """The two copies of evidence_refs must agree; a divergent copy is rejected."""
    state = _state()
    snapshot = _fresh_snapshot()
    assert snapshot["shared_brief"]["evidence_refs"] == snapshot["evidence_refs"]
    # Drop one reference from only one of the two copies.
    snapshot["shared_brief"]["evidence_refs"] = snapshot["shared_brief"]["evidence_refs"][:-1]
    with pytest.raises(ValueError):
        validate_research_state(state, snapshot)


# --- 3. Node entry points reject stale reuse before any model call -----------


def _tracked_llm(text_calls, structured_calls):
    """A fake model that records text and structured invocations separately."""
    llm = MagicMock()
    llm.invoke.side_effect = lambda prompt: (
        text_calls.append(prompt) or AIMessage(content="argument")
    )
    bound = MagicMock()
    bound.invoke.side_effect = lambda prompt: structured_calls.append(prompt)
    llm.with_structured_output.return_value = bound
    return llm


@pytest.mark.unit
def test_bull_node_rejects_incompatible_reused_state_without_calling_model():
    text_calls, structured_calls = [], []
    node = create_bull_researcher(_tracked_llm(text_calls, structured_calls))
    state = _state(research_state=_fresh_snapshot(), company_of_interest="AAPL")
    with run_config({"research_enabled": True}), pytest.raises(ValueError):
        node(state)
    assert text_calls == []
    assert structured_calls == []


@pytest.mark.unit
def test_bear_node_rejects_incompatible_reused_state_without_calling_model():
    """A resume that lands directly on Bear still validates the reused snapshot."""
    text_calls, structured_calls = [], []
    node = create_bear_researcher(_tracked_llm(text_calls, structured_calls))
    state = _state(research_state=_fresh_snapshot(), trade_date="2026-01-10")
    with run_config({"research_enabled": True}), pytest.raises(ValueError):
        node(state)
    assert text_calls == []
    assert structured_calls == []


@pytest.mark.unit
def test_bull_node_accepts_compatible_reused_state_and_calls_model():
    text_calls, structured_calls = [], []
    node = create_bull_researcher(_tracked_llm(text_calls, structured_calls))
    state = _state(research_state=_fresh_snapshot())
    with run_config({"research_enabled": True}):
        result = node(state)
    assert len(text_calls) + len(structured_calls) == 1
    assert result["research_state"]["snapshot_id"] == state["research_state"]["snapshot_id"]


@pytest.mark.unit
def test_bear_node_accepts_compatible_reused_state_and_calls_model():
    text_calls, structured_calls = [], []
    node = create_bear_researcher(_tracked_llm(text_calls, structured_calls))
    state = _state(research_state=_fresh_snapshot())
    with run_config({"research_enabled": True}):
        result = node(state)
    assert len(text_calls) + len(structured_calls) == 1
    assert result["research_state"]["snapshot_id"] == state["research_state"]["snapshot_id"]
