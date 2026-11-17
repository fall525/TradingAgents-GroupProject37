from decimal import Decimal

from tradingagents.portfolio_review import (
    AccountSnapshot,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
    approve,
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
        "snapshot_id": "snap-1",
        "account_version": 3,
    }
    values.update(overrides)
    return AccountSnapshot.from_values(**values)


def _rule():
    return BaselineRule.from_values(alpha_buy="1.0", alpha_sell="0.5", version="demo-v1")


def test_buy_reference_and_concentration_approval():
    result = approve(
        direction="BUY",
        snapshot=_snapshot(),
        rule=_rule(),
        limits=ApprovalLimits.from_values(
            transaction_amount="4000",
            concentration_weight="0.2",
            cash_reserve_ratio="0.2",
        ),
    )
    assert result.status is DecisionStatus.APPROVED
    assert result.reference_quantity == 100
    assert result.approved_quantity == 20
    assert result.binding_constraints == ("concentration",)
    assert result.input_record["input_mode"] == "simulated"
    assert result.input_record["price_source"] == "fixed-test-price"
    assert result.account_after == {
        "cash": Decimal("8000"),
        "shares": 20,
        "account_version": 4,
    }


def test_review_required_is_not_normal_hold():
    result = approve(
        direction="BUY",
        snapshot=_snapshot(),
        rule=_rule(),
        limits=ApprovalLimits.from_values(),
        review_status="PENDING",
    )
    assert result.status is DecisionStatus.REVIEW_REQUIRED
    assert result.approved_quantity is None


def test_invalid_price_is_blocked():
    result = approve(
        direction="BUY",
        snapshot=AccountSnapshot(
            symbol="DEMO",
            currency="USD",
            cash=Decimal("10000"),
            shares=0,
            price=Decimal("0"),
            price_at="2026-11-06T16:00:00Z",
            account_source="fixed-test-account",
            price_source="fixed-test-price",
            input_mode="simulated",
            snapshot_id="snap-invalid",
            account_version=3,
        ),
        rule=_rule(),
        limits=ApprovalLimits.from_values(),
    )
    assert result.status is DecisionStatus.BLOCKED


def test_sell_never_exceeds_existing_shares():
    result = approve(
        direction="SELL",
        snapshot=_snapshot(cash="1000", shares=7, price="100"),
        rule=_rule(),
        limits=ApprovalLimits.from_values(),
    )
    assert result.reference_quantity == 3
    assert result.approved_quantity == 3
    assert result.action == "SELL"
