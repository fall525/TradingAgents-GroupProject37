from decimal import Decimal

from tradingagents.portfolio_review import (
    AcceptedMemoryStore,
    AccountSnapshot,
    ApprovalLimits,
    BaselineRule,
    Candidate,
    DecisionRecord,
    RecordStore,
    ReviewPlan,
    admit_review,
    approve,
    evaluate_review,
    suggest_reduction,
)


def snapshot():
    return AccountSnapshot.from_values(
        symbol="DEMO",
        currency="USD",
        cash="10000",
        shares=0,
        price="100",
        price_at="2026-11-06T16:00:00Z",
        account_source="fixed-account",
        price_source="fixed-price",
        input_mode="simulated",
        snapshot_id="snap-1",
        account_version=3,
    )


def rule():
    return BaselineRule.from_values(alpha_buy="1", alpha_sell="0.5", version="rules-v1")


def limits():
    return ApprovalLimits.from_values(concentration_weight="0.2")


def decision():
    approval = approve(direction="BUY", snapshot=snapshot(), rule=rule(), limits=limits())
    return DecisionRecord.from_approval(
        decision_id="decision-1",
        decision_at="2026-11-06T16:00:00Z",
        snapshot=snapshot(),
        rule=rule(),
        limits=limits(),
        approval=approval,
    )


def test_decision_record_retains_all_numerical_inputs():
    record = decision()

    assert record.reference_quantity == 100
    assert record.approved_quantity == 20
    assert record.to_dict()["snapshot"]["cash"] == "10000"
    assert record.to_dict()["rule"]["version"] == "rules-v1"


def test_record_store_replays_identical_decision_and_review(tmp_path):
    store = RecordStore(tmp_path / "records.json")
    record = decision()
    review = evaluate_review(
        record,
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13"},
    )

    assert store.save_decision(record) is True
    assert store.save_decision(record) is False
    assert store.save_review(review) is True
    assert store.save_review(review) is False
    loaded = RecordStore(tmp_path / "records.json").load()
    assert loaded["decisions"]["decision-1"]["snapshot"]["snapshot_id"] == "snap-1"
    assert loaded["reviews"]["decision-1:2026-11-13"]["status"] == "ACCEPTED"


def test_review_is_pending_until_fixed_window_observation_exists():
    result = evaluate_review(decision(), ReviewPlan(holding_days=5, evaluation_at="2026-11-13"), {})

    assert result.status == "PENDING"
    assert result.scenarios == ()


def test_review_calculates_actual_reference_and_hold_from_one_snapshot():
    result = evaluate_review(
        decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13", "actual_quantity": 20},
    )

    assert result.status == "ACCEPTED"
    values = {scenario.name: scenario for scenario in result.scenarios}
    assert values["ACTUAL"].pnl == Decimal("-300")
    assert values["REFERENCE"].pnl == Decimal("-1500")
    assert values["HOLD"].pnl == Decimal("0")


def test_review_rejects_actual_quantity_above_approval():
    result = evaluate_review(
        decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13", "actual_quantity": 21},
    )

    assert result.status == "REJECTED"


def test_memory_admission_is_append_only_and_deduplicated():
    store = AcceptedMemoryStore()
    review = evaluate_review(
        decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13"},
    )

    assert admit_review(review, store).admitted is True
    duplicate = admit_review(review, store)
    assert duplicate.admitted is False
    assert duplicate.status == "REJECTED"
    assert len(store.records()) == 1


def test_reduction_uses_only_prior_adverse_same_direction_reviews():
    store = AcceptedMemoryStore()
    review = evaluate_review(
        decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13"},
    )
    assert admit_review(review, store).admitted is True

    result = suggest_reduction(
        Candidate("DEMO", "BUY", 40, "2026-11-20", hard_limit=35),
        store,
        "2026-11-20",
    )

    assert result.action == "BUY"
    assert result.quantity == 20
    assert result.quantity <= 40
    assert result.quantity <= 35
    assert result.source_decisions == ("decision-1",)


def test_future_experience_is_not_used_before_as_of_date():
    store = AcceptedMemoryStore()
    review = evaluate_review(
        decision(),
        ReviewPlan(holding_days=5, evaluation_at="2026-11-13"),
        {"price": "85", "price_at": "2026-11-13"},
    )
    admit_review(review, store)

    result = suggest_reduction(Candidate("DEMO", "BUY", 40, "2026-11-10"), store, "2026-11-10")

    assert result.quantity == 40
    assert result.reduced is False
