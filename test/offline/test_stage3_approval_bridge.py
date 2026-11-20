"""Independent combinations of the real Stage 3, manager and approval modules."""

import json
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage

from tradingagents.agents import (
    create_aggressive_debator,
    create_conservative_debator,
    create_neutral_debator,
    create_trader,
)
from tradingagents.agents.managers.portfolio_manager import create_portfolio_manager
from tradingagents.agents.schemas import PortfolioDecision, TraderProposal
from tradingagents.agents.stage3_approval import (
    PortfolioReviewResolution,
    approve_stage3_candidate,
    stage3_review_binding,
)
from tradingagents.agents.stage3_guard import (
    RISK_TEXT_FIELDS,
    ROLES,
    Stage3ContractError,
    Stage3Guard,
)
from tradingagents.agents.stage3_portfolio import (
    RECORD_KEY,
    read_stage3_portfolio_handoff,
    read_stage3_result_handoff,
    wrap_portfolio_receiver,
)
from tradingagents.agents.stage3_quality import REPORT_KEYS
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting
from tradingagents.guardrails.envelope import AnalystReportEnvelope
from tradingagents.portfolio_review import (
    AccountSnapshot,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
)

ANALYSIS_DATE = "2001-01-02"
OPTIONS = {"round_limit": 1, "voting_enabled": False}


class LocalModel:
    def __init__(self, *, vote="Buy", rating="Buy"):
        self.vote = vote
        self.rating = rating

    def with_structured_output(self, schema):
        outer = self

        class Bound:
            def invoke(self, value):
                if schema is TraderProposal:
                    return schema(action="Buy", reasoning="Supplied reports support the proposal")
                if schema is RiskBallot:
                    return schema(action=outer.vote, reasoning="Supplied market and news compared",
                                  evidence_fields=["market_report", "news_report"])
                if schema is PortfolioDecision:
                    return schema(rating=outer.rating, executive_summary="Candidate assessed",
                                  investment_thesis="Evidence and competing risk arguments weighed")
                raise AssertionError(f"Unexpected schema {schema}")

        return Bound()

    def invoke(self, value):
        return AIMessage(content="The opportunity, uncertainty and possible loss were compared")


def completed_state(*, rating="Buy", quality="ok", changed=False,
                    symbol="DEMO", asset_type="stock", trade_date=ANALYSIS_DATE):
    """Exercise actual factories and handoff logic without importing old test fixtures."""
    state = {
        "company_of_interest": symbol, "trade_date": trade_date, "asset_type": asset_type,
        "investment_plan": "Research plan based on the supplied evidence",
        "risk_debate_state": {**dict.fromkeys(RISK_TEXT_FIELDS, ""), "count": 0},
        "messages": [],
    }
    for analyst, field in REPORT_KEYS.items():
        state[field] = f"Supplied {analyst} report"
    if quality is not None:
        state["analyst_quality"] = {
            analyst: AnalystReportEnvelope(
                analyst=analyst, symbol=symbol, trade_date=trade_date, status=quality,
                report_md=state[field], generated_at="observation-boundary",
            ).to_dict()
            for analyst, field in REPORT_KEYS.items()
        }
    model = LocalModel(vote="Sell" if changed else "Buy", rating=rating)
    guard = Stage3Guard(1)
    state.update(guard.wrap_trader(create_trader(model))(state))
    for role, factory in zip(ROLES, (create_aggressive_debator, create_conservative_debator,
                                   create_neutral_debator), strict=True):
        state.update(guard.wrap_risk(factory(model), role)(state))
    options = {**OPTIONS, "voting_enabled": changed}
    if changed:
        voting = Stage3Voting(guard, model)
        for role in ROLES:
            state.update(voting.node(role)(state))
        state.update(voting.finalize(state))
        state.update(voting.handoff(state))
    else:
        state.update(guard.handoff(state))
    before = deepcopy(state)
    node = wrap_portfolio_receiver(create_portfolio_manager(model), preserve_handoff=True, **options)
    update = node(state)
    assert state == before
    state.update(update)
    return state, options


def snapshot(**changes):
    values = {
        "symbol": "DEMO", "currency": "USD", "cash": "1000", "shares": 10, "price": "10",
        "price_at": ANALYSIS_DATE + "T16:00:00+00:00", "account_source": "fixed-account",
        "price_source": "fixed-price", "input_mode": "simulated", "snapshot_id": "fixed-snapshot",
        "account_version": 3,
    }
    values.update(changes)
    return AccountSnapshot.from_values(**values)


def rule():
    return BaselineRule.from_values(alpha_buy="0.25", alpha_sell="0.5", version="fixed-rule")


def inputs(**changes):
    values = {"snapshot": snapshot(), "rule": rule(), "limits": ApprovalLimits.from_values()}
    values.update(changes)
    return values


def cleared_review(state, options, supplied):
    return PortfolioReviewResolution(
        status="CLEARED", binding=stage3_review_binding(state, **options, **supplied),
        reviewer="review-owner", reason="The supplied candidate and frozen account inputs were assessed",
    )


def test_finished_manager_state_and_json_roundtrip_preserve_receiving_evidence():
    state, options = completed_state()
    original = deepcopy(state)
    receipt = read_stage3_result_handoff(state, **options)
    assert state["risk_debate_state"]["latest_speaker"] == "Judge"
    assert receipt["trader_action"] == "Buy"
    persisted = json.loads(json.dumps(state, default=lambda value: value.model_dump()))
    assert read_stage3_result_handoff(persisted, **options) == receipt
    outcome = approve_stage3_candidate(persisted, **options, **inputs())
    assert outcome.approval.status is DecisionStatus.APPROVED
    assert outcome.portfolio_action == "BUY"
    assert state == original
    with pytest.raises(Stage3ContractError):
        read_stage3_portfolio_handoff(state, **options)


def test_pre_manager_ready_state_cannot_reuse_a_stale_portfolio_decision():
    state, options = completed_state()
    state["risk_debate_state"] = deepcopy(state["risk_debate_state"][RECORD_KEY]["risk_snapshot"])
    before = deepcopy(state)
    # These final fields can survive when a caller reuses an earlier run dictionary.
    assert state["final_rating"] == "Buy"
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_RESULT_NOT_COMPLETE"):
        approve_stage3_candidate(state, **options, **inputs())
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_RESULT_NOT_COMPLETE"):
        stage3_review_binding(state, **options, **inputs())
    assert state == before


@pytest.mark.parametrize("rating,action", [
    ("Buy", "BUY"), ("Overweight", "BUY"), ("Hold", "HOLD"),
    ("Underweight", "SELL"), ("Sell", "SELL"),
])
def test_five_manager_ratings_have_explicit_quantity_actions(rating, action):
    state, options = completed_state(rating=rating)
    supplied = inputs()
    review = cleared_review(state, options, supplied)
    outcome = approve_stage3_candidate(state, **options, **supplied, review=review)
    assert outcome.portfolio_rating == rating
    assert outcome.portfolio_action == action
    assert outcome.approval.status is DecisionStatus.APPROVED
    assert outcome.approval.action == action
    if action == "HOLD":
        assert outcome.approval.approved_quantity == 0
    else:
        assert outcome.approval.approved_quantity > 0


@pytest.mark.parametrize("case", ["vote_changed", "manager_changed", "unknown_quality"])
def test_restricted_candidate_requires_explicit_bound_review(case):
    state, options = completed_state(
        changed=case == "vote_changed", rating="Sell" if case != "unknown_quality" else "Buy",
        quality=None if case == "unknown_quality" else "ok",
    )
    supplied = inputs()
    before = deepcopy(state)
    unresolved = approve_stage3_candidate(state, **options, **supplied)
    assert unresolved.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert unresolved.approval.approved_quantity is None
    assert unresolved.approval.account_after is None
    reviewed = approve_stage3_candidate(state, **options, **supplied,
                                       review=cleared_review(state, options, supplied))
    assert reviewed.approval.status is DecisionStatus.APPROVED
    assert state == before


@pytest.mark.parametrize("supplied", [
    inputs(snapshot=None), inputs(rule=None), inputs(limits=None), inputs(snapshot={}),
    inputs(snapshot=snapshot(symbol="OTHER")),
    inputs(snapshot=snapshot(price_at="2001-01-03T16:00:00Z")),
    inputs(snapshot=snapshot(price_at="2001-01-02T16:00:00")),
    inputs(snapshot=snapshot(price_at="unverified-time")),
    inputs(snapshot=snapshot(price_at="2999-01-02T16:00:00Z")),
    inputs(snapshot=replace(snapshot(), price=Decimal("NaN"))),
])
def test_missing_or_unrelated_execution_inputs_cannot_produce_quantity(supplied):
    state, options = completed_state()
    result = approve_stage3_candidate(state, **options, **supplied)
    assert result.approval.status is DecisionStatus.BLOCKED
    assert result.approval.approved_quantity is None
    assert result.approval.account_after is None


@pytest.mark.parametrize("symbol,asset_type", [
    ("BTC-USD", "crypto"), ("BTC-USD", "stock"), ("SPX500", "stock"),
    ("^GSPC", "stock"), ("GC=F", "stock"), ("EURUSD=X", "stock"),
    ("XAUUSD", "stock"), ("EURUSD", "stock"),
])
def test_nonstock_instruments_are_not_approved_as_integer_shares(symbol, asset_type):
    state, options = completed_state(symbol=symbol, asset_type=asset_type)
    result = approve_stage3_candidate(state, **options, **inputs(snapshot=snapshot(symbol=symbol)))
    assert result.approval.status is DecisionStatus.BLOCKED
    assert result.approval.account_after is None


def test_analysis_boundary_cannot_be_future_dated():
    state, options = completed_state(trade_date="2999-01-02")
    result = approve_stage3_candidate(state, **options, **inputs())
    assert result.approval.status is DecisionStatus.BLOCKED


@pytest.mark.parametrize("quote", [
    "2001-01-02T23:30:00-05:00", "2001-01-02T00:30:00+08:00",
])
def test_zoned_quote_uses_shared_utc_analysis_date_boundary(quote):
    state, options = completed_state()
    result = approve_stage3_candidate(state, **options, **inputs(snapshot=snapshot(price_at=quote)))
    assert result.approval.status is DecisionStatus.BLOCKED


@pytest.mark.parametrize("field,change", [
    ("snapshot", {"snapshot_id": "different-snapshot"}),
    ("snapshot", {"account_version": 4}),
    ("snapshot", {"cash": Decimal("999")}),
    ("snapshot", {"shares": 9}),
    ("snapshot", {"price": Decimal("11")}),
    ("snapshot", {"price_at": ANALYSIS_DATE + "T17:00:00Z"}),
    ("rule", {"version": "different-rule"}),
    ("rule", {"alpha_buy": Decimal("0.5")}),
    ("limits", {"transaction_amount": Decimal("10")}),
])
def test_business_review_is_bound_to_all_numerical_inputs(field, change):
    state, options = completed_state(quality=None)
    supplied = inputs()
    review = cleared_review(state, options, supplied)
    changed = {**supplied, field: replace(supplied[field], **change)}
    result = approve_stage3_candidate(state, **options, **changed, review=review)
    assert result.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert result.approval.account_after is None


def test_business_review_is_bound_to_manager_decision_text():
    state, options = completed_state(quality=None)
    supplied = inputs()
    review = cleared_review(state, options, supplied)
    state["final_trade_decision"] += "\nAdditional condition requiring a fresh assessment"
    result = approve_stage3_candidate(state, **options, **supplied, review=review)
    assert result.approval.status is DecisionStatus.REVIEW_REQUIRED


@pytest.mark.parametrize("field", ["past_context", "memory_note"])
def test_business_review_is_bound_to_manager_memory_inputs(field):
    state, options = completed_state(quality=None)
    supplied = inputs()
    review = cleared_review(state, options, supplied)
    state[field] = "A different prior lesson has been attached after review"
    result = approve_stage3_candidate(state, **options, **supplied, review=review)
    assert result.review_binding != review.binding
    assert result.approval.status is DecisionStatus.REVIEW_REQUIRED
    assert result.approval.account_after is None


@pytest.mark.parametrize("review", [False, "CLEARED", {}, {"status": "CLEARED"},
    PortfolioReviewResolution(None, "", "review-owner", "reason"),
    PortfolioReviewResolution("CLEARED", "", "", "reason"),
    PortfolioReviewResolution("CLEARED", "", "review-owner", " "),
])
def test_review_record_shape_cannot_silently_clear_a_restriction(review):
    state, options = completed_state(quality=None)
    result = approve_stage3_candidate(state, **options, **inputs(), review=review)
    assert result.approval.status is DecisionStatus.BLOCKED
    assert result.approval.approved_quantity is None


@pytest.mark.parametrize("status,expected", [("PENDING", DecisionStatus.REVIEW_REQUIRED),
                                            ("REJECTED", DecisionStatus.BLOCKED)])
def test_explicit_pending_and_rejected_dispositions_remain_unapproved(status, expected):
    state, options = completed_state(quality=None)
    supplied = inputs()
    review = replace(cleared_review(state, options, supplied), status=status)
    result = approve_stage3_candidate(state, **options, **supplied, review=review)
    assert result.approval.status is expected
    assert result.approval.account_after is None


@pytest.mark.parametrize("target", ["live_history", "snapshot_history", "record_receipt",
                                    "record_version", "current_plan", "missing_record"])
def test_modified_risk_or_receiving_record_is_rejected(target):
    state, options = completed_state()
    risk = state["risk_debate_state"]
    if target == "live_history":
        risk["history"] += "\nChanged after review"
    elif target == "snapshot_history":
        risk[RECORD_KEY]["risk_snapshot"]["history"] += "\nChanged before manager"
    elif target == "record_receipt":
        risk[RECORD_KEY]["receipt"]["trader_action"] = "Sell"
    elif target == "record_version":
        risk[RECORD_KEY]["contract_version"] = "other-version"
    elif target == "current_plan":
        state["trader_investment_plan"] += "\nChanged proposal"
    else:
        del risk[RECORD_KEY]
    before = deepcopy(state)
    with pytest.raises(Stage3ContractError):
        approve_stage3_candidate(state, **options, **inputs())
    assert state == before


@pytest.mark.parametrize("field,value", [("final_rating", []), ("final_rating", {}),
                                        ("final_trade_decision", []),
                                        ("final_trade_decision", {})])
def test_invalid_manager_output_types_do_not_raise_raw_exceptions(field, value):
    state, options = completed_state()
    state[field] = value
    if field == "final_trade_decision":
        state.pop("final_rating", None)
    result = approve_stage3_candidate(state, **options, **inputs())
    assert result.approval.status in {DecisionStatus.BLOCKED, DecisionStatus.REVIEW_REQUIRED}
    assert result.approval.account_after is None
    with pytest.raises(ValueError):
        stage3_review_binding(state, **options, **inputs())


def test_typed_rating_must_not_conflict_with_rendered_decision():
    state, options = completed_state()
    state["final_rating"] = "Sell"
    result = approve_stage3_candidate(state, **options, **inputs())
    assert result.approval.status in {DecisionStatus.BLOCKED, DecisionStatus.REVIEW_REQUIRED}
    assert result.approval.approved_quantity is None
    assert result.approval.account_after is None


def test_decimal_result_json_is_stable_and_does_not_modify_any_input():
    state, options = completed_state()
    supplied = inputs(snapshot=snapshot(cash="1000.00", price="10.00"))
    before_state, before_supplied = deepcopy(state), deepcopy(supplied)
    result = approve_stage3_candidate(state, **options, **supplied)
    one = json.dumps(result.to_dict(), sort_keys=True, allow_nan=False)
    two = json.dumps(result.to_dict(), sort_keys=True, allow_nan=False)
    assert one == two
    assert isinstance(json.loads(one)["approval"]["account_after"]["cash"], str)
    assert state == before_state
    assert supplied == before_supplied
    result.handoff["quality_status"]["market"] = "missing"
    assert state == before_state


def test_preserved_receiver_isolates_in_place_mutation_before_provider_exception():
    state, options = completed_state()
    state["risk_debate_state"] = deepcopy(state["risk_debate_state"][RECORD_KEY]["risk_snapshot"])
    before = deepcopy(state)
    error = TimeoutError("Terminal portfolio provider failure")

    def mutating_failure(value):
        value["investment_plan"] = "Changed in place before failure"
        value["risk_debate_state"]["history"] = "Changed in place before failure"
        raise error

    receiver = wrap_portfolio_receiver(mutating_failure, preserve_handoff=True, **options)
    with pytest.raises(TimeoutError) as caught:
        receiver(state)
    assert caught.value is error
    assert state == before


def test_preserved_receiver_rejects_nonreturned_mutation_of_protected_inputs():
    state, options = completed_state()
    state["risk_debate_state"] = deepcopy(state["risk_debate_state"][RECORD_KEY]["risk_snapshot"])
    before = deepcopy(state)
    actual_manager = create_portfolio_manager(LocalModel())

    def mutating_manager(value):
        value["investment_plan"] += "\nChanged locally without returning the field"
        return actual_manager(value)

    receiver = wrap_portfolio_receiver(mutating_manager, preserve_handoff=True, **options)
    with pytest.raises(Stage3ContractError):
        receiver(state)
    assert state == before


def test_saved_execution_flag_cannot_be_changed_from_false_to_integer_zero():
    state, options = completed_state()
    record = state["risk_debate_state"][RECORD_KEY]
    assert record["receipt"]["execution_authorized"] is False
    record["receipt"]["execution_authorized"] = 0
    with pytest.raises(Stage3ContractError):
        approve_stage3_candidate(state, **options, **inputs())


def test_final_risk_count_cannot_use_float_equality_with_saved_integer():
    state, options = completed_state()
    risk = state["risk_debate_state"]
    assert type(risk[RECORD_KEY]["risk_snapshot"]["count"]) is int
    risk["count"] = float(risk["count"])
    with pytest.raises(Stage3ContractError):
        approve_stage3_candidate(state, **options, **inputs())


@pytest.mark.parametrize("symbol", ["SUI-USDC", "sUi-uSdC", "BTC-GBP", "btc-jpy", "BTC-CAD", "+++"])
def test_stock_eligibility_blocks_unsupported_symbol_before_sizing(symbol):
    """S3-A-1: a stock-labelled handoff still requires an eligible instrument."""
    state, options = completed_state(symbol=symbol)
    supplied = inputs(snapshot=snapshot(symbol=symbol))
    outcome = approve_stage3_candidate(state, **options, **supplied)
    assert outcome.approval.status is DecisionStatus.BLOCKED
    assert outcome.approval.reference_quantity is None
    assert outcome.approval.approved_quantity is None
    assert outcome.approval.account_after is None
    assert outcome.review_binding is None


@pytest.mark.parametrize("symbol", ["SUI-USDC", "BTC-GBP", "+++"])
def test_stock_eligibility_refuses_business_review_binding_for_unsupported_symbol(symbol):
    """S3-A-1: a separate business review cannot authorize unsupported stock sizing."""
    state, options = completed_state(symbol=symbol)
    with pytest.raises(ValueError):
        stage3_review_binding(state, **options, **inputs(snapshot=snapshot(symbol=symbol)))


def test_stock_eligibility_blocks_graph_application_without_changing_the_ledger(tmp_path):
    """S3-A-1: the public graph entry cannot add a crypto pair to the simulated stock ledger."""
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    from tradingagents.portfolio_review import AccountStore

    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"max_risk_discuss_rounds": 1, "stage3_voting_enabled": False}
    path = tmp_path / "ledger.json"
    previous_state, _ = completed_state(symbol="BRK-B")
    previous = graph.approve_portfolio(previous_state, **inputs(snapshot=snapshot(symbol="BRK-B")),
                                       account_store=AccountStore(path))
    assert previous.account_apply is not None
    before = path.read_bytes()

    crypto_state, _ = completed_state(symbol="SUI-USDC")
    supplied = inputs(snapshot=snapshot(symbol="SUI-USDC"))
    outcome = graph.approve_portfolio(crypto_state, **supplied, account_store=AccountStore(path))
    assert path.read_bytes() == before
    assert outcome.approval.status is DecisionStatus.BLOCKED
    assert outcome.approval.approved_quantity is None
    assert outcome.account_apply is None


@pytest.mark.parametrize("symbol,account_symbol", [("BRK-B", "brk-b"), ("0700.HK", "700.HK")])
def test_stock_eligibility_preserves_share_classes_and_regional_aliases(symbol, account_symbol):
    """S3-A-1: ordinary stock classes and regional tickers retain their existing approval path."""
    state, options = completed_state(symbol=symbol)
    supplied = inputs(snapshot=snapshot(symbol=account_symbol))
    outcome = approve_stage3_candidate(state, **options, **supplied)
    assert outcome.approval.status is DecisionStatus.APPROVED
    assert outcome.approval.approved_quantity == 27
    assert outcome.review_binding == stage3_review_binding(state, **options, **supplied)
