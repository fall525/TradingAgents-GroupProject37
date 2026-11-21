"""Regression coverage for the Stage 4 P1 handoff findings."""

from pathlib import Path

import pandas as pd

from tradingagents.agents.rating import extract_pm_rating, extract_rating
from tradingagents.memory import settlement
from tradingagents.memory.log import TradingMemoryLog
from tradingagents.portfolio_review import (
    AcceptedMemoryStore,
    AccountSnapshot,
    AccountStore,
    ApprovalLimits,
    BaselineRule,
    Candidate,
    DecisionRecord,
    DecisionStatus,
    RecordStore,
    ReviewPlan,
    admit_review,
    approve,
    approve_portfolio_state,
    evaluate_review,
    suggest_reduction,
)


def _snapshot(symbol: str = "DEMO") -> AccountSnapshot:
    return AccountSnapshot.from_values(
        symbol=symbol,
        currency="USD",
        cash="10000",
        shares=0,
        price="100",
        price_at="2026-11-06T16:00:00Z",
        account_source="fixed-test-account",
        price_source="fixed-test-price",
        input_mode="simulated",
        snapshot_id=f"snap-{symbol}",
        account_version=1,
    )


def _rule() -> BaselineRule:
    return BaselineRule.from_values(alpha_buy="1", alpha_sell="0.5", version="v1")


def _limits() -> ApprovalLimits:
    return ApprovalLimits.from_values(concentration_weight="0.2")


def _decision(symbol: str = "DEMO") -> DecisionRecord:
    snapshot = _snapshot(symbol)
    approval = approve(direction="BUY", snapshot=snapshot, rule=_rule(), limits=_limits())
    return DecisionRecord.from_approval(
        decision_id=f"decision-{symbol}",
        decision_at="2026-11-06T16:00:00Z",
        snapshot=snapshot,
        rule=_rule(),
        limits=_limits(),
        approval=approval,
    )


def _legacy_state() -> dict:
    return {
        "company_of_interest": "DEMO",
        "trade_date": "2026-11-06",
        "asset_type": "stock",
        "trader_investment_plan": "Action: Buy\nReasoning: fixed test",
        "risk_debate_state": {
            "latest_speaker": "Neutral Analyst",
            "count": 3,
            "history": "risk history",
        },
        "final_trade_decision": (
            "I cannot make a portfolio recommendation.\nTrader's Rating: Buy"
        ),
        "final_rating": "REVIEW",
        "past_context": "",
        "memory_note": "",
    }


def test_pm_rating_requires_a_pm_owned_rating_line():
    text = "I cannot make a portfolio recommendation.\nTrader's Rating: Buy"

    assert extract_rating(text) == "Buy"
    assert extract_pm_rating(text) is None
    assert extract_pm_rating("- **Rating**: Buy") == "Buy"
    assert extract_pm_rating("Rating: Buy\nRating: Sell") is None


def test_legacy_approval_does_not_trade_explicit_review_with_quoted_rating(tmp_path: Path):
    store = AccountStore(tmp_path / "account.json")
    outcome = approve_portfolio_state(
        _legacy_state(),
        _snapshot(),
        _rule(),
        _limits(),
        account_store=store,
    )

    assert outcome.approval.status is DecisionStatus.BLOCKED
    assert outcome.approval.approved_quantity is None
    assert outcome.account_apply is None
    assert not store.path.exists()


def test_review_rating_is_excluded_from_settlement_and_context(monkeypatch, tmp_path: Path):
    prices = pd.Series([100, 101, 102, 103, 104, 105], index=pd.bdate_range("2024-01-02", periods=6))
    monkeypatch.setattr(settlement, "get_closes", lambda *args, **kwargs: prices.copy())
    log = TradingMemoryLog({"memory_log_path": str(tmp_path / "memory.md")})
    log.store_decision("TEST", "2024-01-02", "Rating: REVIEW\nNeeds review.", rating="REVIEW")
    calls = []

    class Reflector:
        def reflect_on_final_decision(self, **kwargs):
            calls.append(kwargs)
            return "Should never be called for REVIEW."

    result = settlement.settle_pending("TEST", log, Reflector(), {"holding_period_days": 5})

    assert result.settled == []
    assert calls == []
    assert len(log.get_pending_entries()) == 1
    assert log.get_past_context("TEST") == ""


def test_review_uses_exact_window_and_verified_symbol():
    record = _decision()
    plan = ReviewPlan(holding_days=5, evaluation_at="2026-11-13")

    accepted = evaluate_review(
        record, plan, {"symbol": "DEMO", "price": "85", "price_at": "2026-11-13"}
    )
    later = evaluate_review(
        record, plan, {"symbol": "DEMO", "price": "85", "price_at": "2026-11-16"}
    )
    wrong_symbol = evaluate_review(
        record, plan, {"symbol": "OTHER", "price": "85", "price_at": "2026-11-13"}
    )

    assert accepted.status == "ACCEPTED"
    assert accepted.window_at == "2026-11-13"
    assert accepted.symbol == "DEMO"
    assert later.status == "PENDING"
    assert wrong_symbol.status == "REJECTED"


def test_review_memory_cannot_reduce_a_different_symbol():
    review = evaluate_review(
        _decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"symbol": "DEMO", "price": "85", "price_at": "2026-11-13"},
    )
    store = AcceptedMemoryStore()

    assert admit_review(review, store).admitted is True
    result = suggest_reduction(Candidate("OTHER", "BUY", 40, "2026-11-20"), store, "2026-11-20")

    assert result.quantity == 40
    assert result.reduced is False
    assert result.source_decisions == ()


def test_record_store_keeps_pending_trace_separate_from_window_result(tmp_path: Path):
    record = _decision()
    plan = ReviewPlan(holding_days=5, evaluation_at="2026-11-13")
    pending = evaluate_review(record, plan, {})
    accepted = evaluate_review(
        record, plan, {"symbol": "DEMO", "price": "85", "price_at": "2026-11-13"}
    )
    store = RecordStore(tmp_path / "records.json")

    assert store.save_review(pending) is True
    assert store.save_review(accepted) is True
    keys = set(store.load()["reviews"])
    assert keys == {"decision-DEMO:2026-11-13:pending", "decision-DEMO:2026-11-13"}
