"""S3/S4 receiving boundaries for account application and future review."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from decimal import Decimal
from threading import Barrier, BrokenBarrierError

import pytest

import tradingagents.portfolio_review.account as account_module
from tradingagents.memory.log import TradingMemoryLog
from tradingagents.portfolio_review import (
    AccountSnapshot,
    AccountStore,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
    FutureRunKind,
    FutureRunReview,
    apply_memory_feedback,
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


@pytest.mark.parametrize("second_request", ["same-request", "other-request"])
def test_shared_memory_account_serializes_concurrent_applications(monkeypatch, second_request):
    original = snapshot()
    result = approved(original)
    store = AccountStore()
    identity = account_module._application_identity
    concurrent_checks = Barrier(2)

    def scheduled_identity(*args):
        value = identity(*args)
        with suppress(BrokenBarrierError):
            concurrent_checks.wait(timeout=2)
        return value

    monkeypatch.setattr(account_module, "_application_identity", scheduled_identity)

    def apply(request_id):
        try:
            return store.apply(original, result, request_id=request_id)
        except ValueError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(apply, ["same-request", second_request]))

    applied = [item for item in outcomes if not isinstance(item, ValueError)]
    assert sum(not item.idempotent for item in applied) == 1
    if second_request == "same-request":
        assert len(applied) == 2
        assert sum(item.idempotent for item in applied) == 1
        assert applied[0].account_after == applied[1].account_after
    else:
        errors = [item for item in outcomes if isinstance(item, ValueError)]
        assert len(errors) == 1
        assert str(errors[0]) == "account version conflict"


def test_account_store_creates_nested_parent_before_first_application(tmp_path):
    path = tmp_path / "new-account" / "nested" / "account.json"
    original = snapshot()
    result = approved(original)

    first = AccountStore(path).apply(original, result, request_id="nested-request")
    replay = AccountStore(path).apply(original, result, request_id="nested-request")

    assert first.idempotent is False
    assert path.is_file()
    assert replay.idempotent is True
    assert replay.transaction_id == first.transaction_id
    assert replay.account_after == first.account_after
    assert json.loads(path.read_text(encoding="utf-8"))["versions"] == {"DEMO": 3}


@pytest.mark.parametrize("field,value", [
    (("account_after", "cash"), "999999"),
    (("account_after", "shares"), 21.0),
    (("account_after", "account_version"), True),
    (("account_after", "account_version"), 1.0),
    (("snapshot_id",), "different-snapshot"),
    (("transaction_id",), "different-transaction"),
    (("request_identity", "snapshot", "shares"), True),
    (("request_identity", "snapshot", "account_version"), 0.0),
    (("account_after", "cash"), float("nan")),
])
def test_account_replay_rejects_corrupted_persisted_record(tmp_path, field, value):
    path = tmp_path / "account.json"
    original = snapshot(shares=1, account_version=0)
    result = approved(original)
    AccountStore(path).apply(original, result, request_id="same-request")
    data = json.loads(path.read_text(encoding="utf-8"))
    record = data["records"]["same-request"]
    for key in field[:-1]:
        record = record[key]
    record[field[-1]] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(ValueError, match="duplicate request"):
        AccountStore(path).apply(original, result, request_id="same-request")

    assert path.read_bytes() == before


@pytest.mark.parametrize("status", [DecisionStatus.BLOCKED, DecisionStatus.REVIEW_REQUIRED])
def test_unapproved_result_never_creates_a_nested_account_ledger(tmp_path, status):
    path = tmp_path / "new-account" / "nested" / "account.json"
    original = snapshot()
    result = replace(approved(original), status=status, account_after=None)
    store = AccountStore(path)

    with pytest.raises(ValueError, match="approved result"):
        store.apply(original, result, request_id="nested-request")

    assert not path.exists()
    assert store.apply(original, approved(original), request_id="nested-request").idempotent is False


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


@pytest.mark.parametrize("direction", ["BUY", "SELL"])
@pytest.mark.parametrize("quantity,kind", [
    (None, FutureRunKind.REFERENCE),
    (0, FutureRunKind.HOLD),
    (1, FutureRunKind.ACTUAL),
])
def test_future_review_settles_real_memory_once(tmp_path, direction, quantity, kind):
    result = approve(
        direction=direction,
        snapshot=snapshot(),
        rule=BaselineRule.from_values(alpha_buy="0.2", alpha_sell="0.5", version="test-rule"),
        limits=ApprovalLimits.from_values(),
    )
    outcome = review(result, actual_quantity=quantity)
    path = tmp_path / "memory.md"
    log = TradingMemoryLog({"memory_log_path": str(path)})
    rating = direction.title()
    log.store_decision("DEMO", "2026-11-06", f"Rating: {rating}\nRecorded decision.", rating=rating)

    assert outcome.kind is kind
    assert apply_memory_feedback(
        log, "DEMO", "2026-11-06", outcome, "Reviewed outcome.", resolution_date="2026-11-10",
    )
    before = path.read_bytes()
    assert not apply_memory_feedback(
        log, "DEMO", "2026-11-06", outcome, "Repeated outcome.", resolution_date="2026-11-10",
    )

    expected = "+0.0%" if kind is FutureRunKind.HOLD else (
        "+20.0%" if direction == "BUY" else "-20.0%"
    )
    assert not log.get_pending_entries()
    assert log.load_entries()[0]["raw"] == expected
    assert log.load_entries()[0]["alpha"] == expected
    assert "Reviewed outcome." in log.get_past_context("DEMO", as_of="2026-11-11")
    assert log.get_past_context("DEMO", as_of="2026-11-09") == ""
    assert path.read_bytes() == before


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


@pytest.mark.parametrize("persistent", [False, True], ids=["memory", "file"])
def test_initial_application_rejects_same_identity_numerical_substitution(tmp_path, persistent):
    """REQ-INV-018 / S3-A-1: application retains the approved numerical basis."""
    original = snapshot()
    result = approved(original)
    substituted = snapshot(cash="1220", price="20")
    fresh = approved(substituted)
    assert result.approved_quantity == 22
    assert fresh.approved_quantity == 14
    assert result.account_after == {
        "cash": substituted.cash - substituted.price * result.approved_quantity,
        "shares": substituted.shares + result.approved_quantity,
        "account_version": substituted.account_version + 1,
    }
    path = tmp_path / "account.json"
    store = AccountStore(path if persistent else None)

    with pytest.raises(ValueError):
        store.apply(substituted, result, request_id="bound-request")

    assert not path.exists()
    valid = store.apply(original, result, request_id="bound-request")
    assert valid.idempotent is False
    assert valid.account_after == {"cash": "780", "shares": 32, "account_version": 3}


@pytest.mark.parametrize("direction,review_status", [
    ("BUY", "NOT_REQUIRED"),
    ("SELL", "NOT_REQUIRED"),
    ("HOLD", "NOT_REQUIRED"),
    ("BUY", "PENDING"),
])
def test_approval_input_record_binds_every_snapshot_field(direction, review_status):
    """REQ-INV-018 / S3-A-1: all eleven snapshot inputs remain inspectable."""
    result = approve(
        direction=direction,
        snapshot=snapshot(),
        rule=BaselineRule.from_values(alpha_buy="0.2", alpha_sell="0.5", version="test-rule"),
        limits=ApprovalLimits.from_values(),
        review_status=review_status,
    )

    assert result.input_record == {
        "symbol": "DEMO",
        "currency": "USD",
        "cash": "1000",
        "shares": "10",
        "price": "10",
        "price_at": "2026-11-06T16:00:00Z",
        "account_source": "local-test-account",
        "price_source": "local-test-price",
        "input_mode": "simulated",
        "snapshot_id": "boundary-snapshot",
        "account_version": "2",
    }
    expected_status = (DecisionStatus.REVIEW_REQUIRED if review_status == "PENDING"
                       else DecisionStatus.APPROVED)
    assert result.status is expected_status


@pytest.mark.parametrize("field", ["cash", "shares", "price"])
@pytest.mark.parametrize("malformed", ["missing", "typed_number", "mismatched", "empty"])
def test_initial_application_rejects_unbound_numerical_input(tmp_path, field, malformed):
    """REQ-INV-018 / S3-A-1: unverifiable approvals cannot create an account entry."""
    original = snapshot()
    result = approved(original)
    record = dict(result.input_record)
    if malformed == "missing":
        record.pop(field, None)
    elif malformed == "typed_number":
        record[field] = {"cash": 1000, "shares": 10, "price": 10}[field]
    else:
        record[field] = "999" if malformed == "mismatched" else ""
    path = tmp_path / "account.json"
    store = AccountStore(path)

    with pytest.raises(ValueError):
        store.apply(original, replace(result, input_record=record), request_id="bound-request")

    assert not path.exists()
    assert store.apply(original, result, request_id="bound-request").idempotent is False


@pytest.mark.parametrize("field", ["cash", "shares", "price"])
@pytest.mark.parametrize("malformed", ["missing", "typed_number", "mismatched", "empty"])
def test_account_replay_rejects_matching_but_unbound_numerical_record(tmp_path, field, malformed):
    """REQ-INV-018 / S3-A-1: matching legacy or corrupted records cannot bypass binding."""
    original = snapshot()
    result = approved(original)
    path = tmp_path / "account.json"
    store = AccountStore(path)
    store.apply(original, result, request_id="bound-request")
    valid_bytes = path.read_bytes()
    record = dict(result.input_record)
    if malformed == "missing":
        record.pop(field, None)
    elif malformed == "typed_number":
        record[field] = {"cash": 1000, "shares": 10, "price": 10}[field]
    else:
        record[field] = "999" if malformed == "mismatched" else ""
    persisted = json.loads(valid_bytes)
    persisted["records"]["bound-request"]["request_identity"]["approval"]["input_record"] = record
    path.write_text(json.dumps(persisted), encoding="utf-8")
    invalid_bytes = path.read_bytes()

    with pytest.raises(ValueError):
        store.apply(original, replace(result, input_record=record), request_id="bound-request")

    assert path.read_bytes() == invalid_bytes
    path.write_bytes(valid_bytes)
    assert store.apply(original, result, request_id="bound-request").idempotent is True


@pytest.mark.parametrize("direction", ["BUY", "SELL", "HOLD"])
def test_bound_snapshot_first_application_and_saved_replay_remain_valid(tmp_path, direction):
    """REQ-INV-018 / S3-A-1: an unchanged legitimate approval retains replay semantics."""
    original = snapshot()
    result = approve(
        direction=direction,
        snapshot=original,
        rule=BaselineRule.from_values(alpha_buy="0.2", alpha_sell="0.5", version="test-rule"),
        limits=ApprovalLimits.from_values(),
        review_status="NOT_REQUIRED",
    )
    path = tmp_path / "account.json"

    first = AccountStore(path).apply(original, result, request_id="bound-request")
    replay = AccountStore(path).apply(original, result, request_id="bound-request")

    assert first.idempotent is False
    assert replay.idempotent is True
    assert replay.transaction_id == first.transaction_id
    assert replay.account_after == first.account_after
