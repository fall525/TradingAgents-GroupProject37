"""S2-S-1 deterministic fact checker for opening claims.

The checker resolves an evidence id to its original report span and verifies a
claim against that span using explicit value / unit / date / context rules,
returning one of ``report_consistent`` / ``source_linked`` / ``conflict`` /
``unverifiable``. It is model-free and separate from Stage 1 quality.

This step supports clearly identified RSI and closing-price facts first.

Requirement scope: S2-S-1 (no REQ id registered yet; the trace-matrix row is a
documentation gap reported to the supervisor).
"""

from __future__ import annotations

import pytest

from tradingagents.agents.research_support.claims import parse_opening_claims
from tradingagents.agents.research_support.fact_check import (
    VERDICTS,
    check_claim,
    check_fact,
    resolve_evidence,
)

MARKET_REPORT = (
    "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. "
    "Momentum is constructive. (2026-01-05) The trend held all week."
)
REPORTS = {
    "market_report": MARKET_REPORT,
    "sentiment_report": "Retail chatter is mixed and cautious.",
    "news_report": "Fed holds rates steady; capex guidance reiterated.",
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
}


def _ref(report_key="market_report", start=0, end=None, date=None):
    text = REPORTS[report_key]
    end = len(text) if end is None else end
    return {
        "id": f"{report_key}:{start}-{end}",
        "report": report_key,
        "char_span": [start, end],
        "excerpt": text[start:end],
        "date": date,
        "supporting": False,
    }


def _resolved(report_key="market_report", start=0, end=None, date=None):
    return [resolve_evidence(_ref(report_key, start, end, date), REPORTS)]


# --- Resolution ------------------------------------------------------------


@pytest.mark.unit
def test_resolve_evidence_returns_original_span_slice():
    """An evidence id resolves to the original report text at its char span."""
    ref = _ref(start=0, end=len(MARKET_REPORT))
    resolved = resolve_evidence(ref, REPORTS)
    assert resolved is not None
    assert resolved["report"] == "market_report"
    assert resolved["span_text"] == MARKET_REPORT[0:len(MARKET_REPORT)]


@pytest.mark.unit
def test_resolve_evidence_rejects_out_of_range_span():
    """A span outside the report cannot be resolved."""
    ref = _ref(start=5, end=10)
    ref["char_span"] = [5, len(MARKET_REPORT) + 50]
    assert resolve_evidence(ref, REPORTS) is None


# --- Matching facts --------------------------------------------------------


@pytest.mark.unit
def test_matching_rsi_fact_is_report_consistent():
    """RSI at the report's value is report_consistent."""
    verdict = check_fact("The RSI was 58", _resolved())
    assert verdict["verdict"] == "report_consistent"
    assert verdict["metric"] == "rsi"


@pytest.mark.unit
def test_matching_closing_price_fact_is_report_consistent():
    """Closing price at the report's value is report_consistent."""
    verdict = check_fact("The stock closed at 100.5", _resolved())
    assert verdict["verdict"] == "report_consistent"
    assert verdict["metric"] == "price"


# --- Mismatches ------------------------------------------------------------


@pytest.mark.unit
def test_rsi_value_mismatch_is_conflict():
    """RSI with the wrong value conflicts with the span."""
    verdict = check_fact("RSI was 72", _resolved())
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "value"
    assert verdict["metric"] == "rsi"


@pytest.mark.unit
def test_price_value_mismatch_is_conflict():
    """Closing price with the wrong value conflicts with the span."""
    verdict = check_fact("The stock closed at 150.0", _resolved())
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "value"


@pytest.mark.unit
def test_rsi_with_percent_unit_is_conflict():
    """RSI is unitless; a percent-attached RSI value is a unit conflict."""
    verdict = check_fact("RSI 58% today", _resolved())
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "unit"


@pytest.mark.unit
def test_rsi_out_of_range_is_conflict():
    """An RSI outside 0..100 is a unit conflict."""
    verdict = check_fact("RSI was 140", _resolved())
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "unit"


@pytest.mark.unit
def test_price_with_wrong_date_is_conflict():
    """A price claim whose explicit date disagrees with the span date conflicts."""
    resolved = _resolved(date="2026-01-05")
    verdict = check_fact("Closed at 100.5 on 2026-03-01", resolved)
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "date"


@pytest.mark.unit
def test_rsi_context_absent_from_span_is_unverifiable():
    """An RSI fact citing a span that never mentions RSI is unverifiable."""
    news_ref = _ref("news_report")
    resolved = [resolve_evidence(news_ref, REPORTS)]
    verdict = check_fact("RSI was 58", resolved)
    assert verdict["verdict"] == "unverifiable"
    assert verdict["reason"] == "no_supported_span"


# --- Ambiguous references --------------------------------------------------


@pytest.mark.unit
def test_ambiguous_reference_is_unverifiable():
    """A fact with no checkable value pattern is unverifiable, never guessed."""
    verdict = check_fact("Momentum is constructive", _resolved())
    assert verdict["verdict"] == "unverifiable"
    assert verdict["reason"] == "no_supported_fact"


@pytest.mark.unit
def test_no_resolved_span_is_unverifiable():
    """A fact with no resolvable span is unverifiable."""
    verdict = check_fact("RSI was 58", [])
    assert verdict["verdict"] == "unverifiable"
    assert verdict["reason"] == "no_resolved_span"


# --- Opinions --------------------------------------------------------------


@pytest.mark.unit
def test_source_linked_opinion():
    """An opinion citing a resolvable span is source_linked."""
    verdict = check_claim("I think the market is too pessimistic", "opinion", _resolved())
    assert verdict["verdict"] == "source_linked"


@pytest.mark.unit
def test_uncited_opinion_is_unverifiable():
    """An opinion with no resolvable span is unverifiable."""
    verdict = check_claim("I think it will rise", "opinion", [])
    assert verdict["verdict"] == "unverifiable"


@pytest.mark.unit
def test_all_verdicts_are_in_declared_set():
    """Every verdict produced is one of the four declared categories."""
    for verdict in (
        check_fact("RSI was 58", _resolved()),
        check_fact("RSI was 80", _resolved()),
        check_fact("Momentum is constructive", _resolved()),
        check_claim("I think so", "opinion", _resolved()),
    ):
        assert verdict["verdict"] in VERDICTS


# --- Integration through parse_opening_claims ------------------------------


def _all_refs():
    return [_ref("market_report"), _ref("news_report")]


@pytest.mark.unit
def test_parse_conflict_fact_excluded_from_accepted():
    """A conflicting fact is rejected (fact_conflict) and absent from accepted."""
    result = parse_opening_claims(
        {
            "text": "RSI was 72",
            "kind": "fact",
            "priority": "high",
            "evidence_ids": [f"market_report:0-{len(MARKET_REPORT)}"],
        },
        _all_refs(),
        analyst="bull",
        reports=REPORTS,
    )
    assert result["accepted"] == []
    assert any(r["reason"] == "fact_conflict" for r in result["rejected"])


@pytest.mark.unit
def test_parse_consistent_fact_is_accepted():
    """A consistent fact is accepted with its fact_check recorded."""
    result = parse_opening_claims(
        {
            "text": "The RSI was 58",
            "kind": "fact",
            "priority": "high",
            "evidence_ids": [f"market_report:0-{len(MARKET_REPORT)}"],
        },
        _all_refs(),
        analyst="bull",
        reports=REPORTS,
    )
    assert len(result["accepted"]) == 1
    assert result["accepted"][0]["fact_check"]["verdict"] == "report_consistent"


@pytest.mark.unit
def test_parse_unverifiable_fact_is_unresolved_not_accepted():
    """An unverifiable fact is retained as unresolved, outside accepted evidence."""
    result = parse_opening_claims(
        {
            "text": "Momentum is constructive",
            "kind": "fact",
            "priority": "high",
            "evidence_ids": [f"market_report:0-{len(MARKET_REPORT)}"],
        },
        _all_refs(),
        analyst="bull",
        reports=REPORTS,
    )
    assert result["accepted"] == []
    assert len(result["unresolved"]) == 1
    assert result["unresolved"][0]["fact_check"]["verdict"] == "unverifiable"


@pytest.mark.unit
def test_fact_check_is_separate_from_quality():
    """The fact-check verdict lives on the claim record, not in analyst_quality."""
    result = parse_opening_claims(
        {
            "text": "The RSI was 58",
            "kind": "fact",
            "priority": "high",
            "evidence_ids": [f"market_report:0-{len(MARKET_REPORT)}"],
        },
        _all_refs(),
        analyst="bull",
        reports=REPORTS,
    )
    claim = result["accepted"][0]
    assert "fact_check" in claim
    # No analyst_quality envelope is touched or produced by the parser.
    assert "analyst_quality" not in result
