"""Stage 3 evidence remains authoritative through Stage 4 account application."""

from copy import deepcopy

import pytest
from test_stage3_approval_bridge import cleared_review, completed_state, inputs

from tradingagents.agents.stage3_guard import Stage3ContractError
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.portfolio_review import (
    AccountStore,
    DecisionStatus,
    HandoffError,
    Stage3Handoff,
    approve_portfolio_state,
)
from tradingagents.reliability import RecoveryBudget, reliability_scope


def test_integrated_state_requires_explicit_saved_configuration():
    state, _ = completed_state()
    supplied = inputs()
    with pytest.raises(HandoffError, match="configuration"):
        approve_portfolio_state(state, **supplied)
    with pytest.raises(HandoffError, match="configuration"):
        Stage3Handoff.from_state(state)


@pytest.mark.parametrize("field", ["stage3_control", "stage3_vote"])
def test_integrated_receiving_checks_cannot_be_bypassed(field):
    state, options = completed_state(changed=field == "stage3_vote", rating="Sell" if field == "stage3_vote" else "Buy")
    state[field]["status"] = "PENDING"
    with pytest.raises(Stage3ContractError):
        approve_portfolio_state(state, **inputs(), stage3_config=options)


def test_plain_review_status_cannot_clear_integrated_business_review(tmp_path):
    state, options = completed_state(quality=None)
    store = AccountStore(tmp_path / "account.json")
    with pytest.raises(HandoffError, match="bound review"):
        approve_portfolio_state(state, **inputs(), stage3_config=options,
                                review_status="CLEARED", account_store=store)
    assert not store.path.exists()


def test_strict_pipeline_keeps_review_flags_and_bindings(tmp_path):
    state, options = completed_state(quality=None)
    supplied = inputs()
    store = AccountStore(tmp_path / "account.json")
    first = approve_portfolio_state(state, **supplied, stage3_config=options, account_store=store)
    assert first.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert first.handoff.requires_review is True
    assert "evidence_quality" in first.review_reasons
    assert first.review_binding
    assert first.account_apply is None
    assert not store.path.exists()

    reviewed = approve_portfolio_state(
        state, **supplied, stage3_config=options,
        review=cleared_review(state, options, supplied), account_store=store,
    )
    assert reviewed.approval.status is DecisionStatus.APPROVED
    assert reviewed.account_apply is not None
    assert reviewed.account_apply.idempotent is False
    replayed = approve_portfolio_state(
        state, **supplied, stage3_config=options,
        review=cleared_review(state, options, supplied), account_store=store,
    )
    assert replayed.account_apply.idempotent is True


def test_strict_pipeline_cannot_use_a_conflicting_manager_rating(tmp_path):
    state, options = completed_state()
    state["final_rating"] = "Sell"
    store = AccountStore(tmp_path / "account.json")
    outcome = approve_portfolio_state(state, **inputs(), stage3_config=options, account_store=store)
    assert outcome.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert outcome.account_apply is None
    assert not store.path.exists()


def test_strict_pipeline_rejects_stale_review_and_preserves_input(tmp_path):
    state, options = completed_state(quality=None)
    supplied = inputs()
    review = cleared_review(state, options, supplied)
    state["past_context"] = state.get("past_context", "") + " Changed after review"
    before = deepcopy(state)
    store = AccountStore(tmp_path / "account.json")
    outcome = approve_portfolio_state(state, **supplied, stage3_config=options,
                                      review=review, account_store=store)
    assert outcome.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert outcome.account_apply is None
    assert state == before


def test_graph_portfolio_entry_uses_saved_stage3_configuration():
    state, _ = completed_state(quality=None)
    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"max_risk_discuss_rounds": 1, "stage3_voting_enabled": False}
    outcome = graph.approve_portfolio(state, **inputs())
    assert outcome.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert outcome.handoff.requires_review
    assert outcome.review_binding


def test_strict_handoff_maps_the_validated_receipt_without_mutation():
    state, options = completed_state(quality=None)
    before = deepcopy(state)
    received = Stage3Handoff.from_state(state, stage3_config=options)
    assert received.direction == "BUY"
    assert received.quality_status == "review"
    assert received.requires_review is True
    assert received.source_fingerprint
    assert state == before


def test_receipt_only_input_cannot_select_the_legacy_approval_route():
    state, options = completed_state()
    handoff = Stage3Handoff.from_state(state, stage3_config=options)
    with pytest.raises(HandoffError, match="configuration"):
        approve_portfolio_state({"stage3_handoff": handoff.to_dict()}, **inputs())


def test_saved_voting_mode_cannot_be_changed_to_accept_an_unfinished_vote():
    state, options = completed_state(changed=True, rating="Sell")
    with pytest.raises(Stage3ContractError):
        approve_portfolio_state(state, **inputs(), stage3_config={**options, "voting_enabled": False})


def test_integrated_approval_records_one_approval_event():
    state, options = completed_state()
    events = []
    with reliability_scope(RecoveryBudget(), events.append):
        outcome = approve_portfolio_state(state, **inputs(), stage3_config=options)
    assert outcome.approval.status is DecisionStatus.APPROVED
    assert [event for event in events if event["kind"] == "portfolio_approval"] == [
        {"kind": "portfolio_approval", "status": "approved"},
    ]
