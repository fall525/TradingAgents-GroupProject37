"""State integrity with a degraded quality row and malformed persisted vote numbers."""

from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage
from test_stage3_interfaces import finalized_state
from test_stage3_quality import qualified_state

from tradingagents.agents.stage3_guard import Stage3ContractError, Stage3Guard
from tradingagents.agents.stage3_quality import (
    legacy_quality_absent,
    quality_fingerprint,
    quality_statuses,
    report_for_stage3,
)
from tradingagents.agents.stage3_voting import Stage3Voting, seal


def malformed_quality_state(kind):
    state = qualified_state()
    if kind == "nonfinite":
        state["analyst_quality"]["sentiment"]["metrics"] = {"usage": float("nan")}
    elif kind == "object":
        state["analyst_quality"]["sentiment"] = object()
    else:
        item = state["analyst_quality"]["sentiment"]
        item["metrics"] = item
    return state


@pytest.mark.parametrize("kind", ["nonfinite", "object", "cycle"])
def test_unusable_row_does_not_erase_the_fingerprint_of_another_report_provenance(kind):
    state = malformed_quality_state(kind)
    guard = Stage3Guard(1)
    plan = "Action: Hold\nReasoning: Review the supplied evidence restrictions"
    state.update(guard.wrap_trader(lambda _: {
        "trader_investment_plan": plan, "messages": [AIMessage(content=plan)],
    })(state))
    previous = quality_fingerprint(state)
    state["analyst_quality"]["market"]["provenance"].append({"tool": "different_source"})
    assert quality_fingerprint(state) != previous
    called = []

    def should_not_run(value):
        called.append(value)
        raise AssertionError("A changed evidence basis must fail before the role runs")

    with pytest.raises(Stage3ContractError, match="ANALYST_QUALITY_CHANGED"):
        guard.wrap_risk(should_not_run, "Aggressive")(state)
    assert called == []


@pytest.mark.parametrize("kind", ["nonfinite", "object", "cycle"])
def test_projecting_a_malformed_channel_does_not_rehabilitate_or_hide_the_bad_row(kind):
    state = malformed_quality_state(kind)
    before = quality_statuses(state)
    assert len(quality_fingerprint(state)) == 64
    assert quality_statuses(state) == before
    assert before["market"] == "ok" and before["sentiment"] == "unknown"
    assert not legacy_quality_absent(state)
    assert report_for_stage3(state, "sentiment").startswith("[UNAVAILABLE ")
    ballot = {"action": "Buy", "reasoning": "The report needs validation",
              "evidence_fields": ["market_report", "sentiment_report"]}
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNAVAILABLE"):
        Stage3Voting(Stage3Guard(1), None)._ballot(ballot, state, "Aggressive")


def test_serializable_quality_projection_is_stable_after_a_deepcopy():
    state = malformed_quality_state("nonfinite")
    assert quality_fingerprint(deepcopy(state)) == quality_fingerprint(state)


@pytest.mark.parametrize("value", [True, 1.0])
def test_resealed_vote_rejects_stored_weight_values_that_only_compare_equal_to_integers(value):
    state, guard = finalized_state()
    state["stage3_vote"] = seal({**state["stage3_vote"],
                                 "weights": dict.fromkeys(state["stage3_vote"]["weights"], value)})
    before = deepcopy(state)
    with pytest.raises(Stage3ContractError, match="VOTE_WEIGHTS_INVALID"):
        Stage3Voting(guard, None).handoff(state)
    assert state == before


@pytest.mark.parametrize("scores", [
    {"Buy": 3.0, "Hold": 0.0, "Sell": 0.0},
    {"Buy": 3, "Hold": False, "Sell": 0},
    {"Buy": 3, "Hold": -1, "Sell": 0},
    {"Buy": 3, "Sell": 0},
    {"Buy": 3, "Hold": 0, "Sell": 0, "Unknown": 0},
])
def test_resealed_vote_rejects_malformed_stored_score_maps(scores):
    state, guard = finalized_state()
    state["stage3_vote"] = seal({**state["stage3_vote"], "scores": scores})
    before = deepcopy(state)
    with pytest.raises(Stage3ContractError, match="VOTE_SCORES_INVALID"):
        Stage3Voting(guard, None).handoff(state)
    assert state == before


def test_unchanged_valid_persisted_vote_still_passes_without_a_model_call():
    state, guard = finalized_state()
    before = deepcopy(state)
    assert Stage3Voting(guard, None).handoff(state)["stage3_control"]["status"] == "READY"
    assert state == before
