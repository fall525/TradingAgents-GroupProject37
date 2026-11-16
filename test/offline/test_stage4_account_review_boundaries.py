"""S3/S4 receiving boundaries for account application and future review."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest

from tradingagents.portfolio_review import (
    AccountSnapshot,
    AccountStore,
    ApprovalLimits,
    BaselineRule,
    FutureRunKind,
    FutureRunReview,
)
from tradingagents.portfolio_review.approval import approve


def snapshot(**changes):
    values = {
        "symbol": "DEMO",
        "currency": "USD",
        "cash": "1000",
        "shares": 10,
        "price": "10",
        "price_at": "2026-11-06T16:00:00Z",
        "account_source": "local-test-account",
        "price_source": "local-test-price",
        "input_mode": "simulated",
        "snapshot_id": "boundary-snapshot",
        "account_version": 2,
    }
    values.update(changes)
    return AccountSnapshot.from_values(**values)


def approved(value=None):
    return approve(
        direction="BUY",
        snapshot=value or snapshot(),
        rule=BaselineRule.from_values(alpha_buy="0.2", alpha_sell="0.5", version="test-rule"),
        limits=ApprovalLimits.from_values(),
        review_status="NOT_REQUIRED",
    )


def review(result=None, **changes):
    values = {"entry_price": "10", "outcome_price": "12", "holding_days": 2}
    values.update(changes)
    return FutureRunReview.from_approval(result or approved(), **values)


@pytest.mark.parametrize("field,value", [("price_source", "other-price"), ("currency", "EUR")])
def test_account_duplicate_binds_snapshot_and_approval_provenance(tmp_path, field, value):
    store = AccountStore(tmp_path / "account.json")
    original = snapshot()
    store.apply(original, approved(original), request_id="same-request")
    changed = snapshot(**{field: value})
    changed_approval = approved(changed)
    assert changed_approval.account_after == approved(original).account_after

    with pytest.raises(ValueError, match="duplicate request"):
        store.apply(changed, changed_approval, request_id="same-request")


@pytest.mark.parametrize("changes", [{"rule_version": "different-rule"}, {"reference_quantity": 100}])
def test_account_duplicate_does_not_accept_different_approval_with_same_after(tmp_path, changes):
    store = AccountStore(tmp_path / "account.json")
    result = approved()
    store.apply(snapshot(), result, request_id="same-request")

    with pytest.raises(ValueError, match="duplicate request"):
        store.apply(snapshot(), replace(result, **changes), request_id="same-request")


def test_account_duplicate_cannot_bypass_snapshot_identity(tmp_path):
    store = AccountStore(tmp_path / "account.json")
    result = approved()
    store.apply(snapshot(), result, request_id="same-request")

    with pytest.raises(ValueError, match="snapshot"):
        store.apply(snapshot(snapshot_id="another-snapshot"), result, request_id="same-request")


def test_account_replay_persists_full_identity(tmp_path):
    path = tmp_path / "account.json"
    result = approved()
    first = AccountStore(path).apply(snapshot(), result, request_id="same-request")
    replay = AccountStore(path).apply(snapshot(), result, request_id="same-request")

    assert replay.idempotent is True
    assert replay.transaction_id == first.transaction_id
    assert replay.account_after == first.account_after


@pytest.mark.parametrize("changes", [
    {"snapshot_id": None},
    {"approved_quantity": True},
    {"approved_quantity": Decimal("1")},
    {"approved_quantity": -1},
    {"action": "HOLD"},
    {"action": []},
    {"account_after": {"cash": Decimal("1000"), "shares": 999, "account_version": 3}},
])
def test_account_store_rejects_inconsistent_approval_before_persisting(tmp_path, changes):
    path = tmp_path / "account.json"
    with pytest.raises(ValueError):
        AccountStore(path).apply(snapshot(), replace(approved(), **changes))
    assert not path.exists()


def test_account_save_failure_does_not_turn_retry_into_false_replay(tmp_path, monkeypatch):
    store = AccountStore(tmp_path / "account.json")
    save = store._save

    def fail():
        raise OSError("local write failed")

    monkeypatch.setattr(store, "_save", fail)
    with pytest.raises(OSError, match="local write failed"):
        store.apply(snapshot(), approved())
    monkeypatch.setattr(store, "_save", save)

    assert store.apply(snapshot(), approved()).idempotent is False


@pytest.mark.parametrize("version", [True, "2", 2.5, -1])
def test_account_store_does_not_coerce_invalid_persisted_versions(tmp_path, version):
    path = tmp_path / "account.json"
    path.write_text(json.dumps({"records": {}, "versions": {"DEMO": version}}))

    with pytest.raises(ValueError, match="version"):
        AccountStore(path)


@pytest.mark.parametrize("request_id", [True, 1, [], "", " request "])
def test_account_store_requires_a_nonblank_explicit_request_identity(request_id):
    with pytest.raises(ValueError, match="request_id"):
        AccountStore().apply(snapshot(), approved(), request_id=request_id)


def test_zero_actual_fill_is_hold_without_a_directional_return():
    result = review(actual_quantity=0)

    assert result.kind is FutureRunKind.HOLD
    assert result.action == "HOLD"
    assert result.actual_quantity == 0
    assert result.raw_return == Decimal("0")
    assert result.alpha_return == Decimal("0")


def test_actual_fill_cannot_exceed_approved_quantity():
    result = approved()
    with pytest.raises(ValueError, match="approved quantity"):
        review(result, actual_quantity=result.approved_quantity + 1)


def test_partial_fill_is_actual_and_omitted_fill_is_reference():
    actual = review(actual_quantity=1)
    reference = review()

    assert actual.kind is FutureRunKind.ACTUAL
    assert reference.kind is FutureRunKind.REFERENCE
    assert actual.raw_return == reference.raw_return == Decimal("0.2")


@pytest.mark.parametrize("quantity", [None, True, -1, 1.5])
def test_review_rejects_malformed_approved_quantities(quantity):
    with pytest.raises(ValueError, match="approved_quantity"):
        review(replace(approved(), approved_quantity=quantity))


@pytest.mark.parametrize("action", [None, "WAIT", 1])
def test_review_rejects_unrecognized_approval_action(action):
    with pytest.raises(ValueError, match="action"):
        review(replace(approved(), action=action))


def test_review_rejects_positive_fill_for_hold():
    result = replace(approved(), action="HOLD", approved_quantity=0)
    with pytest.raises(ValueError, match="approved quantity"):
        review(result, actual_quantity=1)


def test_review_does_not_accept_arbitrary_price_objects():
    class Price:
        def __str__(self):
            return "12"

    with pytest.raises(ValueError, match="outcome_price"):
        review(outcome_price=Price())


def test_review_reports_invalid_extreme_arithmetic_without_a_result():
    with pytest.raises(ValueError, match="arithmetic"):
        review(entry_price="1e-999999", outcome_price="1e999999")
