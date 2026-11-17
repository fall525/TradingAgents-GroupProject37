"""S3-H-1/S3-I-1: independent portfolio receipt and receiving-entry controls."""

import json
from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage
from test_stage3_contract import risk_node
from test_stage3_graph import ScriptedStage3Model
from test_stage3_quality import qualified_state, sample_state
from test_stage3_voting import VoteModel

from tradingagents.agents.managers.portfolio_manager import create_portfolio_manager
from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError, Stage3Guard
from tradingagents.agents.stage3_portfolio import (
    read_stage3_portfolio_handoff,
    wrap_portfolio_receiver,
)
from tradingagents.agents.stage3_voting import Stage3Voting


def ready_state(*, voting=False, changed=False, quality="ok", weights=None,
                evidence_policy="compatible"):
    state = sample_state() if quality is None else qualified_state(quality)
    if voting and quality != "ok":
        state = qualified_state()
        state["analyst_quality"]["news"]["status"] = quality
    guard = Stage3Guard(1)
    plan = "Action: Buy\nReasoning: Supplied plan\nPosition Sizing: Advisory guidance"
    state.update(guard.wrap_trader(lambda value: {
        "trader_investment_plan": plan, "messages": [AIMessage(content=plan)],
    })(state))
    for role in ROLES:
        state.update(guard.wrap_risk(risk_node(role), role)(state))
    model = None
    if voting:
        model = VoteModel(votes=dict.fromkeys(ROLES, "Sell" if changed else "Buy"))
        vote = Stage3Voting(guard, model, weights, evidence_policy)
        for role in ROLES:
            state.update(vote.node(role)(state))
        state.update(vote.finalize(state))
        state.update(vote.handoff(state))
    else:
        state.update(guard.handoff(state))
    return state, model


@pytest.mark.parametrize("quality", [None, "ok", "partial", "missing", "unknown"])
def test_no_vote_review_and_advisory_receipt_preserve_original_state(quality):
    """S3-H-1/S3-Q-1: no-vote receiving never claims quantity or execution."""
    state, _ = ready_state(quality=quality)
    original = deepcopy(state)
    receipt = read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)
    assert receipt["contract_version"] == "stage3.portfolio_handoff.v1"
    assert receipt["stage3_status"] == "READY"
    assert receipt["initial_trader_plan"] == receipt["trader_investment_plan"]
    assert receipt["initial_trader_action"] == receipt["trader_action"] == "Buy"
    assert receipt["requires_portfolio_review"] is (quality != "ok")
    assert receipt["review_reasons"] == ([] if quality == "ok" else ["evidence_quality"])
    assert receipt["quantity_owner"] == "stage4"
    assert receipt["original_quantity_available"] is False
    assert receipt["execution_authorized"] is False
    assert receipt["fingerprints"]["vote_seal"] is None
    assert len(receipt) == 17
    assert json.loads(json.dumps(receipt, allow_nan=False)) == receipt
    assert state == original


@pytest.mark.parametrize("changed,quality", [(False, "ok"), (True, "ok"),
                                            (False, "unknown"), (True, "partial")])
def test_vote_receipt_original_current_and_review_without_new_model_calls(changed, quality):
    """S3-H-1/S3-V-2: reading a finalized vote is deterministic and read-only."""
    state, model = ready_state(voting=True, changed=changed, quality=quality)
    before, calls = deepcopy(state), model.calls.copy()
    receipt = read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=True)
    assert receipt["initial_trader_plan"] == state["stage3_vote"]["initial_trader_plan"]
    assert receipt["trader_investment_plan"] == state["trader_investment_plan"]
    assert receipt["initial_trader_action"] == "Buy"
    assert receipt["trader_action"] == ("Sell" if changed else "Buy")
    assert receipt["requires_portfolio_review"] is (changed or quality != "ok")
    assert receipt["review_reasons"] == (
        (["direction_changed"] if changed else [])
        + (["evidence_quality"] if quality != "ok" else [])
    )
    assert receipt["fingerprints"]["vote_seal"] == state["stage3_vote"]["seal"]
    assert model.calls == calls
    assert state == before


def test_receipt_mutable_fields_are_independent_of_state():
    """S3-I-1: downstream receipt edits cannot rewrite Stage 3 evidence."""
    state, _ = ready_state()
    original = deepcopy(state)
    receipt = read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)
    receipt["quality_status"]["market"] = "missing"
    receipt["review_reasons"].append("untrusted_change")
    receipt["fingerprints"]["input"] = "different"
    assert state == original


@pytest.mark.parametrize("status", ["IN_PROGRESS", "OTHER", None])
def test_receiver_does_not_promote_uncommitted_state(status):
    """S3-H-1: a prior committed READY is required before reading."""
    state, _ = ready_state()
    state["stage3_control"]["status"] = status
    before = deepcopy(state)
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_HANDOFF_NOT_READY"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)
    assert state == before


@pytest.mark.parametrize("value", [False, 0, "invalid", {}, {"status": "FINALIZED"}])
def test_disabled_vote_mode_rejects_every_non_none_vote(value):
    """S3-H-1: falsey stored values must not select a weaker validation route."""
    state, _ = ready_state()
    state["stage3_vote"] = value
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_VOTING_MODE_MISMATCH"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)


@pytest.mark.parametrize("value", [None, {}, "invalid"])
def test_enabled_vote_mode_rejects_missing_and_malformed_vote(value):
    """S3-H-1: missing vote data never downgrades the original voting mode."""
    state, _ = ready_state(voting=True)
    state["stage3_vote"] = value
    with pytest.raises(Stage3ContractError, match="VOTE_STATE_INVALID"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=True)


def test_real_finalized_vote_cannot_be_received_as_no_vote():
    """S3-H-1: a completed vote cannot be bypassed by changing the caller mode."""
    state, _ = ready_state(voting=True)
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_VOTING_MODE_MISMATCH"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)


@pytest.mark.parametrize("value", [0, 1, "true", None])
def test_mode_requires_real_bool(value):
    """S3-H-1: numeric and string aliases are not accepted as saved mode."""
    state, _ = ready_state()
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_VOTING_MODE_INVALID"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=value)
    with pytest.raises(Stage3ContractError, match="PORTFOLIO_VOTING_MODE_INVALID"):
        wrap_portfolio_receiver(lambda value: {}, round_limit=1, voting_enabled=value)


@pytest.mark.parametrize("settings", [
    {"round_limit": 2}, {"evidence_policy": "strict"},
    {"weights": {"Aggressive": 2, "Conservative": 1, "Neutral": 1}},
])
def test_saved_run_configuration_must_match(settings):
    """S3-I-1/S3-R-1: rounds, policy and weights retain the original meaning."""
    state, _ = ready_state(voting=True)
    options = {"round_limit": 1, "voting_enabled": True, **settings}
    with pytest.raises(Stage3ContractError):
        read_stage3_portfolio_handoff(state, **options)


def test_matching_strict_weights_are_saved_by_wrapper():
    """S3-I-1: mutating the caller's weight object cannot alter the wrapper."""
    weights = {"Aggressive": 2, "Conservative": 1, "Neutral": 1}
    state, _ = ready_state(voting=True, weights=weights, evidence_policy="strict")
    result = {}
    receiver = wrap_portfolio_receiver(
        lambda value: result, round_limit=1, voting_enabled=True,
        weights=weights, evidence_policy="strict",
    )
    weights["Aggressive"] = 5
    assert receiver(state) is result


@pytest.mark.parametrize("field", ["investment_plan", "market_report", "trader_investment_plan"])
def test_protected_text_changes_block_original_receiver(field):
    """S3-I-1: a READY label does not rehabilitate modified source evidence."""
    state, _ = ready_state()
    state[field] += "\nAltered after handoff"
    called = []
    receiver = wrap_portfolio_receiver(lambda value: called.append(value),
                                       round_limit=1, voting_enabled=False)
    with pytest.raises(Stage3ContractError):
        receiver(state)
    assert not called


@pytest.mark.parametrize("channel", ["risk", "quality"])
def test_changed_risk_or_provenance_cannot_be_received(channel):
    """S3-I-1: histories and original quality metadata remain protected."""
    state, _ = ready_state()
    if channel == "risk":
        state["risk_debate_state"]["history"] += "\nUncommitted argument"
    else:
        state["analyst_quality"]["market"]["provenance"].append({"tool": "different_source"})
    with pytest.raises(Stage3ContractError):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)


def test_wrapper_preserves_output_identity_and_terminal_exception():
    """S3-AUDIT-1: the receiver does not fabricate a result after a failure."""
    state, _ = ready_state()
    result = {"final_trade_decision": "Receiver decision", "final_rating": "REVIEW"}
    seen = []

    def node(value):
        seen.append(value)
        return result

    assert wrap_portfolio_receiver(node, round_limit=1, voting_enabled=False)(state) is result
    assert seen[0] is state
    error = TimeoutError("terminal portfolio request")

    def fails(value):
        raise error

    with pytest.raises(TimeoutError) as caught:
        wrap_portfolio_receiver(fails, round_limit=1, voting_enabled=False)(state)
    assert caught.value is error


@pytest.mark.parametrize("voting", [False, True])
def test_real_portfolio_factory_keeps_output_contract_and_call_count(voting):
    """S3-H-1/S3-AUDIT-1: receiving retains the actual manager's interface."""
    state, _ = ready_state(voting=voting)
    before = deepcopy(state)
    model = ScriptedStage3Model()
    result = wrap_portfolio_receiver(create_portfolio_manager(model),
                                    round_limit=1, voting_enabled=voting)(state)
    assert set(result) == {"risk_debate_state", "final_trade_decision", "final_rating"}
    assert result["final_rating"] == "Buy"
    assert result["risk_debate_state"]["latest_speaker"] == "Judge"
    assert model.calls == {"PortfolioDecision": 1}
    assert state == before


def test_actual_manager_terminal_text_exception_retains_identity():
    """S3-AUDIT-1: a real factory's terminal failure cannot become a Hold."""
    state, _ = ready_state()
    before = deepcopy(state)
    error = TimeoutError("terminal portfolio text request")
    calls = []

    class FailedModel:
        def with_structured_output(self, schema):
            raise NotImplementedError("text-only test provider")

        def invoke(self, prompt):
            calls.append(prompt)
            raise error

    receiver = wrap_portfolio_receiver(create_portfolio_manager(FailedModel()),
                                       round_limit=1, voting_enabled=False)
    with pytest.raises(TimeoutError) as caught:
        receiver(state)
    assert caught.value is error
    assert len(calls) == 1
    assert state == before


def test_post_manager_risk_state_is_not_a_new_stage3_handoff():
    """S3-I-1: receiving must retain the manager-before snapshot."""
    state, _ = ready_state()
    result = create_portfolio_manager(ScriptedStage3Model())(state)
    state.update(result)
    with pytest.raises(Stage3ContractError, match="RISK_SPEAKER_INVALID"):
        read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)


@pytest.mark.parametrize("value", [None, [], "invalid"])
def test_non_mapping_input_never_reaches_receiver(value):
    """S3-H-1: malformed input cannot be confused with missing optional data."""
    with pytest.raises(Stage3ContractError, match="INPUT_STATE_INVALID"):
        read_stage3_portfolio_handoff(value, round_limit=1, voting_enabled=False)
