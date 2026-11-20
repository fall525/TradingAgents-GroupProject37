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
def test_explicit_future_price_date_is_conflict():
    """A price claim explicitly dated after trade_date is rejected (conflict)."""
    resolved = _resolved()
    verdict = check_fact(
        "Closed at 100.5 on 2026-03-01", resolved, trade_date="2026-01-09"
    )
    assert verdict["verdict"] == "conflict"


@pytest.mark.unit
def test_price_date_uncited_is_unverifiable():
    """A non-future date the citation cannot establish marks the claim unverifiable."""
    undated = {"market_report": "ACME closed at 100.5 on strong volume."}
    ref = {
        "id": "market_report:0-37",
        "report": "market_report",
        "char_span": [0, len(undated["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, undated)]
    verdict = check_fact(
        "Closed at 100.5 on 2026-01-06", resolved, trade_date="2026-01-09"
    )
    assert verdict["verdict"] == "unverifiable"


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


# --- S2-Q-1 regressions ----------------------------------------------------

# A span whose closing price carries a euro symbol; a $ claim must conflict.
_CURRENCY_REPORT = (
    "ACME closed at €100.5 in London. (2026-01-05) Trading was calm that day."
)
# A report whose future-dated passage states a price the cited span excludes.
_FUTURE_REPORT = (
    "RSI at 58 today, momentum firm. (2026-01-05) The trend held all week. "
    "(2026-02-10) It later closed at 130.0 after the news."
)
_FUTURE_REPORTS = {"market_report": _FUTURE_REPORT}


def _res(reports, report_key="market_report", start=0, end=None):
    text = reports[report_key]
    end = len(text) if end is None else end
    ref = {
        "id": f"{report_key}:{start}-{end}",
        "report": report_key,
        "char_span": [start, end],
        "date": None,
        "supporting": False,
    }
    return [resolve_evidence(ref, reports)]


@pytest.mark.unit
def test_rsi_date_mismatch_is_conflict():
    """An RSI fact dated differently from its cited span conflicts (date bound to the value)."""
    # The RSI sits in a directly dated passage; a different claim date conflicts.
    reports = {"market_report": "The RSI was 58 on strong volume. (2026-01-05) The trend held."}
    ref = {
        "id": "market_report:0-38",
        "report": "market_report",
        "char_span": [0, len("The RSI was 58 on strong volume. (2026-01-05)")],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, reports)]
    verdict = check_fact("The RSI was 58 on 2026-01-06", resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "date"
    assert verdict["metric"] == "rsi"


@pytest.mark.unit
def test_closing_price_currency_mismatch_is_conflict():
    """A $ price against a € span is a currency conflict, even at the right value."""
    reports = {"market_report": _CURRENCY_REPORT}
    verdict = check_fact(
        "The stock closed at $100.5",
        _res(reports, end=len("ACME closed at €100.5 in London.")),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "currency"
    assert verdict["metric"] == "price"


@pytest.mark.unit
def test_closing_price_currency_match_is_consistent():
    """A € price against a € span is consistent (currency bound to the value)."""
    reports = {"market_report": _CURRENCY_REPORT}
    verdict = check_fact(
        "The stock closed at €100.5",
        _res(reports, end=len("ACME closed at €100.5 in London.")),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "report_consistent"


@pytest.mark.unit
def test_future_price_outside_cited_span_is_conflict():
    """A price only present in a future-dated passage not cited conflicts."""
    verdict = check_fact(
        "The stock closed at 130.0",
        _res(_FUTURE_REPORTS, end=len("RSI at 58 today, momentum firm.")),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "conflict"


@pytest.mark.unit
def test_future_dated_span_observation_is_excluded():
    """A span observation dated after trade_date is excluded from matching."""
    # Span covers the future price sentence too; with trade_date before it, the
    # future 130.0 observation must not satisfy the claim.
    verdict = check_fact(
        "The stock closed at 130.0",
        _res(_FUTURE_REPORTS),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] in {"conflict", "unverifiable"}


@pytest.mark.unit
def test_compound_claim_with_one_wrong_fact_is_conflict():
    """A claim with a correct RSI and a wrong price is a conflict, not accepted."""
    verdict = check_fact(
        "The RSI was 58 and the stock closed at 150.0",
        _res(REPORTS),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "conflict"


@pytest.mark.unit
def test_compound_claim_all_correct_is_consistent():
    """A compound claim whose every fact matches is report_consistent."""
    verdict = check_fact(
        "The RSI was 58 and the stock closed at 100.5",
        _res(REPORTS),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "report_consistent"
    assert verdict["facts"] == 2


# --- Rejected claim stays out of the actual Manager prompt -----------------


def _claim_scale_state():
    from langchain_core.messages import HumanMessage

    return {
        "messages": [HumanMessage(content="NVDA")],
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": "2026-01-09",
        "instrument_context": "The instrument to analyze is `NVDA`.",
        "market_report": MARKET_REPORT,
        "sentiment_report": REPORTS["sentiment_report"],
        "news_report": REPORTS["news_report"],
        "fundamentals_report": REPORTS["fundamentals_report"],
        "analyst_quality": {
            a: {
                "schema_version": "1.0",
                "analyst": a,
                "symbol": "NVDA",
                "trade_date": "2026-01-09",
                "report_md": {
                    "market": MARKET_REPORT,
                    "sentiment": REPORTS["sentiment_report"],
                    "news": REPORTS["news_report"],
                    "fundamentals": REPORTS["fundamentals_report"],
                }[a],
                "status": "ok",
                "findings": [],
                "coverage": {},
            }
            for a in ("market", "sentiment", "news", "fundamentals")
        },
        "investment_debate_state": {
            "history": "", "bull_history": "", "bear_history": "",
            "current_response": "", "count": 0,
        },
    }


@pytest.mark.unit
def test_rejected_claim_text_absent_from_manager_prompt(monkeypatch):
    """A rejected-only opening emits a neutral summary; its text never reaches the Manager."""
    import copy
    from unittest.mock import MagicMock

    from tradingagents.agents.managers.research_manager import create_research_manager
    from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
    from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
    from tradingagents.dataflows.config import run_config

    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    rejected_marker = "WRONG_PRICE_130_TEXT_ONLY_IN_REJECTED"

    bull = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = {
        "claims": [
            {"text": f"{rejected_marker} closed at 130.0", "kind": "fact",
             "priority": "high",
             "evidence_ids": [f"market_report:0-{len(MARKET_REPORT)}"]},
        ]
    }
    bull.with_structured_output.return_value = structured
    bull.invoke.side_effect = AssertionError("text route must not run")

    bear = MagicMock()
    bear.with_structured_output.return_value = structured
    bear.invoke.side_effect = AssertionError("text route must not run")

    manager = MagicMock()
    manager.with_structured_output.side_effect = NotImplementedError
    captured = {}

    def _manager_invoke(prompt):
        captured["prompt"] = prompt
        return MagicMock(
            content="**Recommendation**: Hold\n**Rationale**: n/a\n**Strategic Actions**: n/a"
        )

    manager.invoke.side_effect = _manager_invoke

    with run_config({"research_enabled": True}):
        state = _claim_scale_state()
        before = copy.deepcopy(state["analyst_quality"])
        bull_out = create_bull_researcher(bull)(state)
        # The rejected claim never enters the Bull's debate history.
        assert rejected_marker not in bull_out["investment_debate_state"]["history"]
        state_after_bull = {**state, **bull_out}
        bear_out = create_bear_researcher(bear)(state_after_bull)
        state_after_bear = {**state_after_bull, **bear_out}
        create_research_manager(manager)(state_after_bear)
        # Stage 1 quality is untouched by fact checking.
        assert state["analyst_quality"] == before

    assert "prompt" in captured
    assert rejected_marker not in captured["prompt"]
    # The neutral summary is what appears instead.
    assert "without any claim that could be accepted" in captured["prompt"]


# --- S2-Q-1 remaining regressions ------------------------------------------


def _real_brief_refs(report_text, trade_date="2026-01-09"):
    """Build the real shared brief and return (refs, original report map)."""
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    quality = {
        a: {
            "schema_version": "1.0",
            "analyst": a,
            "symbol": "NVDA",
            "trade_date": trade_date,
            "report_md": report_text if a == "market" else "",
            "status": "ok",
            "findings": [],
            "coverage": {},
        }
        for a in ("market", "sentiment", "news", "fundamentals")
    }
    state = {
        "company_of_interest": "NVDA",
        "trade_date": trade_date,
        "market_report": report_text,
        "sentiment_report": "",
        "news_report": "",
        "fundamentals_report": "",
        "analyst_quality": quality,
    }
    snapshot = build_research_state(state)
    return snapshot["evidence_refs"], {"market_report": report_text}


@pytest.mark.unit
def test_two_date_span_real_brief_retains_historical_excludes_future():
    """A span with a historical and a future observation keeps only the past one.

    Uses the real shared brief to obtain a genuine report id/span; the resolved
    span deliberately covers both dated passages. The historical RSI matches,
    the future-dated price is excluded and cannot satisfy a price claim.
    """
    from tradingagents.agents.research_support.fact_check import (
        resolve_claim_refs,
        resolve_evidence,
    )

    report = (
        "RSI was 58 on solid volume today. (2026-01-05) Momentum held through the week. "
        "(2026-02-10) Later price closed at 130.0 in a breakout."
    )
    refs, reports = _real_brief_refs(report)
    market_refs = [r for r in refs if r["report"] == "market_report"]
    assert market_refs, "the real brief must contain a market evidence id"
    # Confirm the real brief id resolves to a genuine original-report span.
    resolved_ref = resolve_evidence(market_refs[0], reports)
    assert resolved_ref is not None
    assert resolved_ref["span_text"] == report[market_refs[0]["char_span"][0]:market_refs[0]["char_span"][1]]

    # A span covering both dated passages (historical + future).
    full = [{"report": "market_report", "char_span": [0, len(report)], "span_text": report}]

    historical = check_fact("The RSI was 58", full, trade_date="2026-01-09")
    assert historical["verdict"] == "report_consistent"

    future = check_fact("The stock closed at 130.0", full, trade_date="2026-01-09")
    assert future["verdict"] == "conflict"
    assert future["reason"] == "future_date"

    # resolve_claim_refs via the real id also yields the historical span text.
    via_brief = resolve_claim_refs([market_refs[0]["id"]], refs, reports)
    assert via_brief


@pytest.mark.unit
def test_future_dated_claim_rejected_when_source_undated():
    """An explicitly future-dated claim is rejected even if the source has no date."""
    undated = {"market_report": "ACME closed at 100.5 on strong volume."}
    ref = {
        "id": "market_report:0-37",
        "report": "market_report",
        "char_span": [0, len(undated["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, undated)]
    verdict = check_fact(
        "The stock closed at 100.5 on 2026-03-01", resolved, trade_date="2026-01-09"
    )
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "future_date"


@pytest.mark.unit
def test_claim_currency_citation_cannot_establish_is_unverifiable():
    """A $ claim against a source that names no currency is unverifiable."""
    undated = {"market_report": "ACME closed at 100.5 on strong volume."}
    ref = {
        "id": "market_report:0-37",
        "report": "market_report",
        "char_span": [0, len(undated["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, undated)]
    verdict = check_fact("The stock closed at $100.5", resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "unverifiable"


@pytest.mark.unit
def test_claim_currency_matching_established_is_consistent():
    """A € claim against a € source is consistent."""
    reports = {"market_report": "ACME closed at €100.5 in London today."}
    ref = {
        "id": "market_report:0-38",
        "report": "market_report",
        "char_span": [0, len(reports["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, reports)]
    verdict = check_fact("The stock closed at €100.5", resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "report_consistent"


@pytest.mark.unit
def test_claim_rsi_unit_on_claim_and_span_validated():
    """A percent RSI claim and an out-of-range span RSI are both unit conflicts."""
    # Claim-side unit: "RSI 58%" is not a unitless RSI.
    claim_bad = check_fact("RSI 58%", _res(REPORTS), trade_date="2026-01-09")
    assert claim_bad["verdict"] == "conflict"
    assert claim_bad["reason"] == "unit"

    # Span-side unit: the cited report states an impossible RSI.
    bad_span = {"market_report": "The RSI at 140 was clearly wrong. (2026-01-05)"}
    ref = {
        "id": "market_report:0-30",
        "report": "market_report",
        "char_span": [0, len(bad_span["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, bad_span)]
    span_bad = check_fact("The RSI was 140", resolved, trade_date="2026-01-09")
    assert span_bad["verdict"] == "conflict"
    assert span_bad["reason"] == "unit"


@pytest.mark.unit
def test_mixed_claim_with_unverifiable_extra_is_unverifiable():
    """A supported fact plus an unverifiable factual assertion is unverifiable."""
    verdict = check_fact(
        "The RSI was 58 and revenue grew 20 percent",
        _res(REPORTS),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "unverifiable"


@pytest.mark.unit
def test_mixed_claim_with_conflict_still_conflicts():
    """A mixed claim whose checked fact conflicts is a conflict, not unverifiable."""
    verdict = check_fact(
        "The RSI was 72 and revenue grew 20 percent",
        _res(REPORTS),
        trade_date="2026-01-09",
    )
    assert verdict["verdict"] == "conflict"


# --- S2-Q-1 conservative matching (false positives fixed) ------------------


@pytest.mark.unit
def test_two_date_brief_span_historical_consistent_future_not_accepted():
    """Real brief + resolve_claim_refs: $100 (historical) consistent, $999 (future) not.

    Builds the shared brief from the two-date report with trade_date 2026-01-09,
    resolves the actual brief id/span, and asserts the historical price is
    consistent while the future price (2026-01-12) cannot be accepted.
    """
    from tradingagents.agents.research_support.fact_check import resolve_claim_refs
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    report = "NVDA closed at $100 on 2026-01-05. NVDA closed at $999 on 2026-01-12."
    quality = {
        a: {
            "schema_version": "1.0",
            "analyst": a,
            "symbol": "NVDA",
            "trade_date": "2026-01-09",
            "report_md": report if a == "market" else "",
            "status": "ok",
            "findings": [],
            "coverage": {},
        }
        for a in ("market", "sentiment", "news", "fundamentals")
    }
    state = {
        "company_of_interest": "NVDA",
        "trade_date": "2026-01-09",
        "market_report": report,
        "sentiment_report": "",
        "news_report": "",
        "fundamentals_report": "",
        "analyst_quality": quality,
    }
    snapshot = build_research_state(state)
    refs = snapshot["evidence_refs"]
    market_ids = [r["id"] for r in refs if r["report"] == "market_report"]
    assert market_ids, "the real brief must contain a market evidence id"

    resolved = resolve_claim_refs(market_ids, refs, {"market_report": report})
    assert resolved, "the resolved brief span must be usable in the assertions"
    # The resolved span is the real report slice behind the brief id.
    start, end = resolved[0]["char_span"]
    assert resolved[0]["span_text"] == report[start:end]

    historical = check_fact("NVDA closed at $100", resolved, trade_date="2026-01-09")
    assert historical["verdict"] == "report_consistent"

    future = check_fact("NVDA closed at $999", resolved, trade_date="2026-01-09")
    assert future["verdict"] == "conflict"
    assert future["reason"] == "future_date"


@pytest.mark.unit
def test_percent_rsi_source_does_not_confirm_unitless_rsi():
    """A '58 %' source cannot confirm a unitless RSI 58 claim."""
    report = {"market_report": "The RSI at 58 % indicates momentum."}
    ref = {
        "id": "market_report:0-34",
        "report": "market_report",
        "char_span": [0, len(report["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, report)]
    verdict = check_fact("RSI 58", resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "conflict"
    assert verdict["reason"] == "unit"


@pytest.mark.unit
def test_negated_rsi_source_does_not_confirm_positive_rsi():
    """'RSI was not 58' cannot confirm a positive RSI 58 claim (unverifiable)."""
    report = {"market_report": "The RSI was not 58 last week."}
    ref = {
        "id": "market_report:0-27",
        "report": "market_report",
        "char_span": [0, len(report["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, report)]
    verdict = check_fact("RSI 58", resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "unverifiable"


@pytest.mark.unit
def test_mixed_rsi_plus_unchecked_clause_is_unverifiable():
    """'RSI 58 and revenue fell' is not fully consistent after only RSI is checked."""
    verdict = check_fact(
        "RSI 58 and revenue fell", _res(REPORTS), trade_date="2026-01-09"
    )
    assert verdict["verdict"] == "unverifiable"


@pytest.mark.unit
def test_uncertain_claims_excluded_from_accepted():
    """Unit-conflict, negated and mixed claims never enter accepted evidence."""
    refs = _all_refs()
    market_end = len(MARKET_REPORT)
    cases = [
        {"text": "RSI 58", "kind": "fact", "priority": "high",
         "evidence_ids": [f"market_report:0-{market_end}"]},  # consistent -> accepted
        {"text": "RSI 58 %", "kind": "fact", "priority": "high",
         "evidence_ids": [f"market_report:0-{market_end}"]},  # unit conflict
        {"text": "RSI 58 and revenue fell", "kind": "fact", "priority": "high",
         "evidence_ids": [f"market_report:0-{market_end}"]},  # mixed -> unverifiable
    ]
    result = parse_opening_claims(
        cases, refs, analyst="bull", reports=REPORTS, trade_date="2026-01-09"
    )
    accepted_texts = [c["text"] for c in result["accepted"]]
    assert accepted_texts == ["RSI 58"]
    assert "RSI 58 %" not in accepted_texts
    assert "RSI 58 and revenue fell" not in accepted_texts
    assert any(r["reason"] == "fact_conflict" for r in result["rejected"])
    assert [c["text"] for c in result["unresolved"]] == ["RSI 58 and revenue fell"]


@pytest.mark.unit
def test_ambiguous_claim_date_is_unverifiable_even_when_value_matches():
    """A claim with two competing dates is unverifiable though the value matches.

    "2026-01-05 RSI 58 on 2026-01-12" cannot pin the RSI to one date; the cited
    report confirms "RSI 58" but the claim must still be unverifiable and kept
    out of accepted evidence.
    """
    report = {"market_report": "The RSI was 58 on strong volume."}
    ref = {
        "id": "market_report:0-30",
        "report": "market_report",
        "char_span": [0, len(report["market_report"])],
        "date": None,
        "supporting": False,
    }
    resolved = [resolve_evidence(ref, report)]
    claim = "2026-01-05 RSI 58 on 2026-01-12"
    verdict = check_fact(claim, resolved, trade_date="2026-01-09")
    assert verdict["verdict"] == "unverifiable"
    assert verdict["reason"] == "ambiguous_date"

    # It also stays out of accepted evidence when routed through the parser.
    result = parse_opening_claims(
        {"text": claim, "kind": "fact", "priority": "high",
         "evidence_ids": ["market_report:0-30"]},
        [dict(ref)],
        analyst="bull",
        reports=report,
        trade_date="2026-01-09",
    )
    assert result["accepted"] == []
    assert [c["text"] for c in result["unresolved"]] == [claim]
