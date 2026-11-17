"""Numerical approval boundaries for injected S3/S4 inputs."""

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal, getcontext, localcontext
from fractions import Fraction

import pytest

from tradingagents.portfolio_review import (
    AccountSnapshot,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
    approve,
)


def snapshot(**changes):
    values = {
        "symbol": "DEMO", "currency": "USD", "cash": "1000", "shares": 100,
        "price": "10", "price_at": "observation-boundary", "account_source": "fixed-account",
        "price_source": "fixed-price", "input_mode": "simulated", "snapshot_id": "fixed-snapshot",
        "account_version": 1,
    }
    values.update(changes)
    return AccountSnapshot.from_values(**values)


def rule():
    return BaselineRule.from_values(alpha_buy="0.5", alpha_sell="0.5", version="fixed-rule")


def approval(**changes):
    values = {"direction": "BUY", "snapshot": snapshot(), "rule": rule(),
              "limits": ApprovalLimits.from_values()}
    values.update(changes)
    return approve(**values)


@pytest.mark.parametrize("field", [
    "symbol", "currency", "price_at", "account_source", "price_source", "input_mode", "snapshot_id",
])
@pytest.mark.parametrize("value", [None, "", "   ", 0, False, []])
def test_snapshot_constructor_rejects_missing_or_nontext_identity(field, value):
    with pytest.raises(ValueError, match=field):
        snapshot(**{field: value})


def test_snapshot_constructor_normalizes_only_surrounding_text_whitespace():
    value = snapshot(symbol=" DEMO ", currency=" USD ", snapshot_id=" fixed-snapshot ")
    assert value.symbol == "DEMO"
    assert value.currency == "USD"
    assert value.snapshot_id == "fixed-snapshot"


@pytest.mark.parametrize("field,value", [
    ("cash", Decimal("NaN")), ("cash", Decimal("Infinity")),
    ("cash", Decimal("-Infinity")), ("cash", "1000"), ("cash", True),
    ("price", Decimal("NaN")), ("price", Decimal("Infinity")),
    ("price", Decimal("0")), ("price", Decimal("-1")), ("price", 10.0),
    ("shares", True), ("shares", 1.0), ("shares", -1),
    ("account_version", True), ("account_version", 1.0), ("account_version", -1),
    ("symbol", None), ("symbol", " "), ("currency", None),
    ("price_at", None), ("account_source", None), ("price_source", None),
    ("snapshot_id", None), ("snapshot_id", " fixed-snapshot "), ("input_mode", None),
])
def test_direct_snapshot_cannot_bypass_validation(field, value):
    injected = replace(snapshot(), **{field: value})
    with pytest.raises(ValueError):
        injected.validate()
    result = approval(snapshot=injected)
    assert result.status is DecisionStatus.BLOCKED
    assert result.approved_quantity is None
    assert result.account_after is None


@pytest.mark.parametrize("field,value", [
    ("alpha_buy", Decimal("NaN")), ("alpha_buy", Decimal("Infinity")),
    ("alpha_buy", Decimal("-1")), ("alpha_buy", True), ("alpha_buy", "0.5"),
    ("alpha_sell", Decimal("NaN")), ("alpha_sell", Decimal("1.1")),
    ("alpha_sell", Decimal("-0.1")), ("version", None), ("version", " "),
])
def test_direct_rule_cannot_bypass_validation(field, value):
    injected = replace(rule(), **{field: value})
    with pytest.raises(ValueError):
        injected.validate()
    result = approval(rule=injected)
    assert result.status is DecisionStatus.BLOCKED
    assert result.account_after is None


@pytest.mark.parametrize("field,value", [
    ("transaction_amount", Decimal("Infinity")), ("transaction_amount", Decimal("NaN")),
    ("transaction_amount", Decimal("-1")), ("transaction_amount", True),
    ("concentration_weight", Decimal("NaN")), ("concentration_weight", Decimal("1.1")),
    ("concentration_weight", Decimal("-0.1")), ("cash_reserve_ratio", Decimal("Infinity")),
    ("cash_reserve_ratio", Decimal("1.1")), ("cash_reserve_ratio", "0.5"),
])
def test_direct_limits_cannot_bypass_validation(field, value):
    injected = ApprovalLimits(**{field: value})
    with pytest.raises(ValueError):
        injected.validate()
    result = approval(limits=injected)
    assert result.status is DecisionStatus.BLOCKED
    assert result.account_after is None


@pytest.mark.parametrize("field,value", [
    ("snapshot", None), ("snapshot", {}), ("rule", None), ("rule", {}),
    ("limits", None), ("limits", {}), ("direction", None), ("direction", True),
    ("direction", b"BUY"), ("review_status", None), ("review_status", True),
    ("review_status", []), ("review_status", " "),
])
def test_invalid_approval_inputs_return_blocked_instead_of_raising(field, value):
    result = approval(**{field: value})
    assert result.status is DecisionStatus.BLOCKED
    assert result.approved_quantity is None
    assert result.account_after is None


@pytest.mark.parametrize("value", [True, False, None, [], Decimal("NaN"), Decimal("Infinity")])
def test_numeric_constructors_reject_invalid_values(value):
    with pytest.raises(ValueError):
        snapshot(cash=value)
    with pytest.raises(ValueError):
        BaselineRule.from_values(alpha_buy=value, alpha_sell="0.5", version="fixed-rule")
    if value is not None:
        with pytest.raises(ValueError):
            ApprovalLimits.from_values(transaction_amount=value)


def test_sell_amount_limit_caps_execution_without_rewriting_reference():
    original = snapshot()
    before = deepcopy(original)
    result = approval(direction="SELL", snapshot=original,
                      limits=ApprovalLimits.from_values(transaction_amount="10"))
    assert result.status is DecisionStatus.APPROVED
    assert result.reference_quantity == 50
    assert result.approved_quantity == 1
    assert result.binding_constraints == ("transaction_amount",)
    assert result.account_after == {"cash": Decimal("1010"), "shares": 99, "account_version": 2}
    assert original == before


def test_zero_sell_amount_limit_is_a_valid_no_trade():
    result = approval(direction="SELL", limits=ApprovalLimits.from_values(transaction_amount="0"))
    assert result.status is DecisionStatus.APPROVED
    assert result.action == "HOLD"
    assert result.reference_quantity == 50
    assert result.approved_quantity == 0
    assert result.account_after == {"cash": Decimal("1000"), "shares": 100, "account_version": 1}


def test_pending_review_never_produces_account_after_state():
    result = approval(review_status="PENDING")
    assert result.status is DecisionStatus.REVIEW_REQUIRED
    assert result.approved_quantity is None
    assert result.account_after is None


def test_valid_review_and_direction_strings_accept_surrounding_whitespace():
    result = approval(direction=" buy ", review_status=" not_required ")
    assert result.status is DecisionStatus.APPROVED
    assert result.action == "BUY"


def test_decimal_overflow_is_blocked_without_escaping():
    result = approval(snapshot=snapshot(cash="1E999999999"))
    assert result.status is DecisionStatus.BLOCKED
    assert result.account_after is None


def test_rounding_must_not_allow_a_negative_cash_after_state():
    result = approval(snapshot=snapshot(cash="0.99999999999999999999999999999", price="1", shares=0),
                      rule=BaselineRule.from_values(alpha_buy="1", alpha_sell="0.5", version="fixed-rule"))
    assert result.status is DecisionStatus.BLOCKED
    assert result.account_after is None


@pytest.mark.parametrize("shares,cash", [(0, "100"), (1, "199")])
@pytest.mark.parametrize("weight,expected", [
    ("0.0099999999999999999999999999999999999999", 0),
    ("0.01", 1),
    ("0.0100000000000000000000000000000000000001", 1),
], ids=["below", "equal", "above"])
def test_concentration_boundary_uses_the_exact_supplied_limit(shares, cash, weight, expected):
    """REQ-INV-018 / S3-A-1: rounding cannot enlarge the configured stock limit."""
    original = snapshot(cash=cash, shares=shares, price="1")
    supplied_rule = rule()
    limits = ApprovalLimits.from_values(concentration_weight=weight)
    before = deepcopy((original, supplied_rule, limits))
    exact_value = Fraction(original.cash) + Fraction(original.price) * original.shares
    total_share_bound = Fraction(limits.concentration_weight) * exact_value / Fraction(original.price)
    exact_quantity = max(
        0, total_share_bound.numerator // total_share_bound.denominator - original.shares,
    )
    assert exact_quantity == expected

    with localcontext() as context:
        context.prec = 28
        result = approval(snapshot=original, rule=supplied_rule, limits=limits)

    assert result.status is DecisionStatus.APPROVED
    assert result.approved_quantity == exact_quantity
    assert result.action == ("HOLD" if expected == 0 else "BUY")
    assert result.account_after == {
        "cash": original.cash - expected,
        "shares": original.shares + expected,
        "account_version": original.account_version + bool(expected),
    }
    assert (original, supplied_rule, limits) == before


def test_concentration_limit_is_preserved_under_reduced_decimal_precision():
    """REQ-INV-018 / S3-A-1: ordinary inputs cannot round up to an extra share."""
    original = snapshot(cash="99999.99", shares=0, price="100")
    supplied_rule = rule()
    limits = ApprovalLimits.from_values(concentration_weight="0.1")
    before = deepcopy((original, supplied_rule, limits))
    precision = getcontext().prec
    exact_bound = Fraction("0.1") * Fraction(original.cash) / Fraction(original.price)
    expected = exact_bound.numerator // exact_bound.denominator
    assert expected == 99

    with localcontext() as context:
        context.prec = 6
        result = approval(snapshot=original, rule=supplied_rule, limits=limits)

    assert getcontext().prec == precision
    assert result.status is DecisionStatus.APPROVED
    assert result.approved_quantity == expected
    assert result.action == "BUY"
    actual_weight = Fraction(original.price) * result.account_after["shares"] / Fraction(original.cash)
    assert actual_weight <= Fraction(limits.concentration_weight)
    assert (original, supplied_rule, limits) == before
