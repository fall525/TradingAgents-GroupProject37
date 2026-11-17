from decimal import Decimal

import pytest

from tradingagents.portfolio_review import (
    AccountSnapshot,
    AccountStore,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
    FutureRunKind,
    FutureRunReview,
    Stage3Handoff,
    apply_memory_feedback,
    approve_portfolio_state,
)


def _snapshot(**overrides):
    values = {
        "symbol": "DEMO",
        "currency": "USD",
        "cash": "10000",
        "shares": 0,
        "price": "100",
        "price_at": "2026-11-06T16:00:00Z",
        "account_source": "fixed-test-account",
        "price_source": "fixed-test-price",
        "input_mode": "simulated",
        "snapshot_id": "snap-stage4",
        "account_version": 3,
    }
    values.update(overrides)
    return AccountSnapshot.from_values(**values)


def _rule():
    return BaselineRule.from_values(alpha_buy="1.0", alpha_sell="0.5", version="demo-v1")


def _limits():
    return ApprovalLimits.from_values(
        transaction_amount="4000",
        concentration_weight="0.2",
        cash_reserve_ratio="0.2",
    )


def _state(**overrides):
    state = {
        "company_of_interest": "DEMO",
        "trade_date": "2026-11-06",
        "asset_type": "stock",
        "trader_investment_plan": "Action: Buy\nReasoning: fixed test",
        "risk_debate_state": {
            "latest_speaker": "Neutral Analyst",
            "count": 3,
            "history": "risk history",
        },
        "final_trade_decision": "Rating: Buy\nExecutive Summary: enter",
        "final_rating": "Buy",
        "past_context": "",
        "memory_note": "",
    }
    state.update(overrides)
    return state


def test_stage3_handoff_is_ready_and_fingerprinted_from_completed_state():
    handoff = Stage3Handoff.from_state(_state())

    assert handoff.stage3_status == "READY"
    assert handoff.direction == "BUY"
    assert handoff.symbol == "DEMO"
    assert handoff.execution_authorized is False
    assert handoff.fingerprint


def test_explicit_stage3_handoff_is_accepted():
    handoff = Stage3Handoff.from_mapping(
        {
            "contract_version": "stage3.portfolio_handoff.v1",
            "stage3_status": "READY",
            "company_of_interest": "DEMO",
            "trade_date": "2026-11-06",
            "trader_action": "Hold",
            "trader_investment_plan": "Action: Hold\nReasoning: wait",
            "quality_status": {"market": "ok"},
            "execution_authorized": False,
        }
    )

    assert handoff.direction == "HOLD"
    assert handoff.quality_status == "ok"


def test_portfolio_approval_uses_manager_direction_and_requires_review_on_change():
    state = _state(
        final_trade_decision="Rating: Sell\nExecutive Summary: exit",
        final_rating="Sell",
    )

    outcome = approve_portfolio_state(state, _snapshot(), _rule(), _limits())

    assert outcome.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert "portfolio_direction_changed" in outcome.review_reasons
    assert outcome.approval.approved_quantity is None


def test_portfolio_rating_can_be_read_from_decision_text():
    state = _state(final_rating=None, final_trade_decision="**Rating**: Buy\n\nEnter")

    outcome = approve_portfolio_state(state, _snapshot(), _rule(), _limits())

    assert outcome.portfolio_rating == "BUY"
    assert outcome.approval.status is DecisionStatus.APPROVED


def test_snapshot_mismatch_is_blocked_before_sizing():
    outcome = approve_portfolio_state(
        _state(), _snapshot(symbol="OTHER"), _rule(), _limits()
    )

    assert outcome.approval.status is DecisionStatus.BLOCKED
    assert "snapshot_symbol_mismatch" in outcome.review_reasons


def test_snapshot_timestamp_is_compared_as_a_utc_date():
    outcome = approve_portfolio_state(
        _state(),
        _snapshot(price_at="2026-11-07T00:30:00+08:00"),
        _rule(),
        _limits(),
    )

    assert outcome.approval.status is DecisionStatus.APPROVED


def test_account_store_applies_once_and_replays_same_request(tmp_path):
    outcome = approve_portfolio_state(_state(), _snapshot(), _rule(), _limits())
    store = AccountStore(tmp_path / "account.json")

    first = store.apply(_snapshot(), outcome.approval)
    replay = store.apply(_snapshot(), outcome.approval)
    persisted = AccountStore(tmp_path / "account.json").apply(_snapshot(), outcome.approval)

    assert first.idempotent is False
    assert replay.idempotent is True
    assert persisted.idempotent is True
    assert first.account_after["shares"] == 20


def test_pipeline_can_apply_approved_result_to_account_store(tmp_path):
    store = AccountStore(tmp_path / "account.json")

    outcome = approve_portfolio_state(
        _state(), _snapshot(), _rule(), _limits(), account_store=store
    )

    assert outcome.account_apply is not None
    assert outcome.account_apply.idempotent is False


def test_account_store_rejects_stale_version(tmp_path):
    outcome = approve_portfolio_state(_state(), _snapshot(), _rule(), _limits())
    store = AccountStore(tmp_path / "account.json")
    store.apply(_snapshot(), outcome.approval)

    with pytest.raises(ValueError, match="account version"):
        store.apply(_snapshot(snapshot_id="snap-new"), outcome.approval)


def test_future_run_review_distinguishes_actual_reference_and_hold():
    approval = approve_portfolio_state(_state(), _snapshot(), _rule(), _limits()).approval

    actual = FutureRunReview.from_approval(
        approval,
        entry_price=Decimal("100"),
        outcome_price=Decimal("110"),
        holding_days=5,
        actual_quantity=20,
    )
    reference = FutureRunReview.from_approval(
        approval,
        entry_price=Decimal("100"),
        outcome_price=Decimal("105"),
        holding_days=5,
    )
    hold = FutureRunReview.from_approval(
        approval.__class__(
            status=DecisionStatus.APPROVED,
            action="HOLD",
            reference_quantity=0,
            approved_quantity=0,
            limits={},
            binding_constraints=(),
            reason="zero quantity",
            rule_version="demo-v1",
            snapshot_id="snap-stage4",
            input_record={},
            account_after={},
        ),
        entry_price=Decimal("100"),
        outcome_price=Decimal("100"),
        holding_days=5,
    )

    assert actual.kind is FutureRunKind.ACTUAL
    assert reference.kind is FutureRunKind.REFERENCE
    assert hold.kind is FutureRunKind.HOLD
    assert actual.raw_return == Decimal("0.10")


def test_future_review_updates_existing_memory_entry(tmp_path):
    class MemoryStub:
        def update_with_outcome(self, **values):
            self.values = values
            return True

    log = MemoryStub()
    approval = approve_portfolio_state(_state(), _snapshot(), _rule(), _limits()).approval
    review = FutureRunReview.from_approval(
        approval,
        entry_price="100",
        outcome_price="110",
        holding_days=5,
        actual_quantity=20,
    )

    updated = apply_memory_feedback(log, "DEMO", "2026-11-06", review, "The call worked.")

    assert updated is True
    assert log.values["ticker"] == "DEMO"
    assert log.values["raw_return"] == Decimal("0.10")
