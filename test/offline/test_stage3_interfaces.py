"""Receiving contracts for preserved research text and advisory portfolio handoff."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from test_stage3_quality import qualified_state, sample_state
from test_stage3_voting import VoteModel, complete_debate

from tradingagents.agents.schemas import (
    PortfolioRating,
    ResearchPlan,
    TraderAction,
    TraderProposal,
    render_research_plan,
)
from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError, Stage3Guard
from tradingagents.agents.stage3_quality import quality_statuses, report_for_stage3
from tradingagents.agents.stage3_voting import Stage3Voting, seal
from tradingagents.agents.trader.trader import create_trader


def test_research_hold_remains_input_and_does_not_force_the_trader_action():
    state = sample_state()
    plan = render_research_plan(ResearchPlan(
        recommendation=PortfolioRating.HOLD,
        rationale="Research output validation did not establish a directional case",
        strategic_actions="Reassess after the missing research support is available",
    ))
    state["investment_plan"] = plan
    proposal = TraderProposal(action=TraderAction.BUY, reasoning="Trader assesses the available report")
    model = SimpleNamespace(with_structured_output=lambda schema: SimpleNamespace(
        invoke=lambda prompt: proposal))
    update = Stage3Guard(1).wrap_trader(create_trader(model))(state)
    assert state["investment_plan"] == plan
    assert update["stage3_control"]["trader_action"] == "Buy"
    assert "research_state" not in state


@pytest.mark.parametrize("code", ["D-2", "D-4"])
def test_report_level_error_is_read_from_findings_and_never_from_a_status_alias(code):
    state = qualified_state()
    state["analyst_quality"]["news"]["findings"] = [{"id": code, "severity": "error"}]
    original = deepcopy(state)
    assert state["analyst_quality"]["news"]["status"] == "ok"
    assert quality_statuses(state)["news"] == "missing"
    assert "news supplied evidence" not in report_for_stage3(state, "news")
    assert state == original


@pytest.mark.parametrize("code", ["D-3", "ID-3"])
def test_warning_retains_report_with_a_corroboration_restriction(code):
    state = qualified_state()
    state["analyst_quality"]["news"]["findings"] = [{"id": code, "severity": "warn"}]
    assert quality_statuses(state)["news"] == "partial"
    assert "news supplied evidence" in report_for_stage3(state, "news")
    assert "requires corroboration" in report_for_stage3(state, "news")


def test_error_is_not_an_upstream_status_value():
    state = qualified_state()
    state["analyst_quality"]["news"]["status"] = "error"
    assert quality_statuses(state)["news"] == "unknown"
    assert report_for_stage3(state, "news").startswith("[UNAVAILABLE ")


def finalized_state(*, changed=False):
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel(votes=dict.fromkeys(ROLES, "Sell" if changed else "Buy")))
    for role in ROLES:
        state.update(voting.node(role)(state))
    state.update(voting.finalize(state))
    state.update(voting.handoff(state))
    return state, guard


@pytest.mark.parametrize("changed", [False, True])
def test_downstream_can_validate_the_handoff_without_making_another_model_request(changed):
    state, guard = finalized_state(changed=changed)
    original = deepcopy(state)
    reader = Stage3Voting(guard, None)
    assert reader.handoff(state)["stage3_control"]["status"] == "READY"
    assert state["stage3_vote"]["requires_portfolio_review"] is changed
    assert state == original
    assert "requested_quantity" not in state
    assert "final_trade_decision" not in state


@pytest.mark.parametrize("changed", [False, True])
def test_a_resealed_but_inconsistent_review_flag_cannot_pass_the_handoff(changed):
    state, guard = finalized_state(changed=changed)
    vote = state["stage3_vote"]
    state["stage3_vote"] = seal({**vote, "requires_portfolio_review": not changed})
    with pytest.raises(Stage3ContractError, match="VOTE_REVIEW_FLAG_CHANGED"):
        Stage3Voting(guard, None).handoff(state)


def test_direction_change_does_not_copy_old_price_or_size_guidance_into_the_candidate():
    state, guard = complete_debate()
    original = "Action: Buy\nReasoning: Initial view\nEntry Price: OLD_ENTRY\nPosition Sizing: OLD_SIZE"
    state["trader_investment_plan"] = original
    from tradingagents.agents.stage3_voting import digest
    state["stage3_control"]["proposal_fingerprint"] = digest(original)
    voting = Stage3Voting(guard, VoteModel(votes=dict.fromkeys(ROLES, "Sell")))
    for role in ROLES:
        state.update(voting.node(role)(state))
    state.update(voting.finalize(state))
    assert state["stage3_vote"]["initial_trader_plan"] == original
    assert "OLD_ENTRY" not in state["trader_investment_plan"]
    assert "OLD_SIZE" not in state["trader_investment_plan"]
    assert state["stage3_vote"]["requires_portfolio_review"] is True


def test_terminal_trader_exception_is_preserved_without_a_synthetic_hold():
    state = sample_state()
    original = deepcopy(state)
    failure = TimeoutError("terminal request timeout")

    def failed_node(value):
        raise failure

    with pytest.raises(TimeoutError) as caught:
        Stage3Guard(1).wrap_trader(failed_node)(state)
    assert caught.value is failure
    assert state == original
    assert "stage3_control" not in state
    assert "trader_investment_plan" not in state
