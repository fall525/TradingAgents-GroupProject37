"""Single-phase risk voting, with scripted models and no network calls."""

from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_stage3_graph import ScriptedStage3Model
from test_stage3_quality import envelope, install_producer_quality_contract, qualified_state

from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError, Stage3Guard
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting, tally, validate_weights
from tradingagents.graph import setup
from tradingagents.graph.conditional_logic import ConditionalLogic


class VoteModel(ScriptedStage3Model):
    def __init__(self, *, votes=None, fail_once_vote=None, plain=False):
        super().__init__()
        self.votes = votes or dict.fromkeys(ROLES, "Buy")
        self.fail_once_vote = fail_once_vote
        self.plain = plain

    def _reply(self, prompt):
        role = next(role for role in ROLES if f"{role} Risk Analyst submitting" in str(prompt))
        self.calls[f"{role} Vote"] += 1
        if role == self.fail_once_vote:
            self.fail_once_vote = None
            raise RuntimeError("vote provider unavailable")
        return RiskBallot(action=self.votes[role], reasoning="Supplied evidence supports this ballot",
                          evidence_fields=["market_report"])

    def with_structured_output(self, schema):
        if schema is RiskBallot:
            if self.plain:
                raise NotImplementedError("scripted JSON text path")
            return SimpleNamespace(invoke=self._reply)
        return super().with_structured_output(schema)

    def invoke(self, prompt):
        if "Risk Analyst submitting one final ballot" in str(prompt):
            return AIMessage(content=self._reply(prompt).model_dump_json())
        return super().invoke(prompt)


def complete_debate():
    state = qualified_state()
    guard = Stage3Guard(1)
    state.update(guard.wrap_trader(lambda s: {"trader_investment_plan": "Action: Buy\nReasoning: Supplied plan",
                                            "messages": [AIMessage(content="Action: Buy\nReasoning: Supplied plan")]})(state))
    from test_stage3_contract import risk_node
    for role in ROLES:
        state.update(guard.wrap_risk(risk_node(role), role)(state))
    return state, guard


def voting_graph(monkeypatch, model, rounds=1):
    install_producer_quality_contract(monkeypatch)
    def market(state):
        report = "Available technical evidence"
        merged = {**state, "market_report": report}
        return {"market_report": report,
                "analyst_quality": {"market": envelope(merged, "market")},
                "messages": [AIMessage(content=report)]}
    monkeypatch.setattr(setup, "create_market_analyst", lambda llm: market)
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=rounds)
    return setup.GraphSetup(model, model, logic, 1, stage3_voting_enabled=True).setup_graph(["market"])


@pytest.mark.parametrize("rounds", [1, 2])
@pytest.mark.parametrize("plain", [False, True])
def test_vote_mode_commits_one_ballot_per_role_after_any_debate_depth(monkeypatch, rounds, plain):
    model = VoteModel(plain=plain)
    result = voting_graph(monkeypatch, model, rounds).compile().invoke(qualified_state())
    assert result["stage3_vote"]["status"] == "FINALIZED"
    assert set(result["stage3_vote"]["ballots"]) == set(ROLES)
    assert result["stage3_control"]["status"] == "READY"
    assert result["risk_debate_state"]["count"] == len(ROLES) * rounds
    for role in ROLES:
        assert model.calls[f"{role} Vote"] == 1
    assert model.calls["TraderProposal"] == 1
    assert model.calls["PortfolioDecision"] == 1


def test_tied_vote_blocks_portfolio_manager_in_real_graph(monkeypatch):
    model = VoteModel(votes=dict(zip(ROLES, ["Buy", "Hold", "Sell"], strict=True)))
    with pytest.raises(Stage3ContractError) as caught:
        voting_graph(monkeypatch, model).compile().invoke(qualified_state())
    assert caught.value.code == "VOTE_TIE"
    assert model.calls["PortfolioDecision"] == 0


def test_checkpoint_resume_does_not_repeat_an_already_committed_vote(monkeypatch):
    model = VoteModel(plain=True, fail_once_vote="Conservative")
    graph = voting_graph(monkeypatch, model).compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "stage3-vote-resume"}}
    with pytest.raises(RuntimeError, match="vote provider unavailable"):
        graph.invoke(qualified_state(), config)
    saved = graph.get_state(config).values
    assert set(saved["stage3_vote"]["ballots"]) == {"Aggressive"}
    result = graph.invoke(None, config)
    assert result["stage3_vote"]["status"] == "FINALIZED"
    assert model.calls["Aggressive Vote"] == 1
    assert model.calls["TraderProposal"] == 1


@pytest.mark.parametrize("weights", [{}, {"Aggressive": 1},
    {"Aggressive": True, "Conservative": 1, "Neutral": 1},
    {"Aggressive": 0, "Conservative": 1, "Neutral": 1},
    {"Aggressive": float("nan"), "Conservative": 1, "Neutral": 1}])
def test_invalid_weights_are_rejected(weights):
    with pytest.raises(Stage3ContractError, match="VOTE_WEIGHTS_INVALID"):
        validate_weights(weights)


def test_weighted_tally_is_deterministic_and_not_a_model_vote_count():
    ballots = {role: {"action": action} for role, action in zip(ROLES, ["Buy", "Sell", "Hold"], strict=True)}
    scores, winner = tally(ballots, {"Aggressive": 3, "Conservative": 1, "Neutral": 1})
    assert winner == "Buy"
    assert scores == {"Buy": 3, "Hold": 1, "Sell": 1}


def test_voting_before_complete_debate_is_rejected():
    state, guard = complete_debate()
    state["risk_debate_state"]["count"] = 0
    with pytest.raises(Stage3ContractError):
        Stage3Voting(guard, VoteModel()).node("Aggressive")(state)


def test_second_ballot_from_same_role_is_rejected():
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel())
    state.update(voting.node("Aggressive")(state))
    with pytest.raises(Stage3ContractError, match="VOTE_ALREADY_RECORDED"):
        voting.node("Aggressive")(state)


def test_finalization_requires_all_roles():
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel())
    state.update(voting.node("Aggressive")(state))
    with pytest.raises(Stage3ContractError, match="VOTE_INCOMPLETE"):
        voting.finalize(state)


def test_changed_vote_is_rejected_even_if_the_action_is_valid():
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel())
    state.update(voting.node("Aggressive")(state))
    state["stage3_vote"]["ballots"]["Aggressive"]["action"] = "Sell"
    with pytest.raises(Stage3ContractError, match="VOTE_STATE_CHANGED"):
        voting.node("Conservative")(state)


@pytest.mark.parametrize("ballot,code", [
    ({"action": "Buy", "reasoning": "Evidence", "evidence_fields": ["missing_key"]}, "VOTE_EVIDENCE_INVALID"),
    ({"action": "Buy", "reasoning": "Evidence", "evidence_fields": []}, "VOTE_EVIDENCE_UNCORROBORATED"),
    ({"action": "Hold", "reasoning": " ", "evidence_fields": []}, "VOTE_REASON_EMPTY"),
    ({"action": "Ignore", "reasoning": "Evidence", "evidence_fields": []}, "VOTE_OUTPUT_INVALID"),
])
def test_invalid_ballot_fields_fail_closed(ballot, code):
    state, guard = complete_debate()
    with pytest.raises(Stage3ContractError, match=code):
        Stage3Voting(guard, VoteModel())._ballot(ballot, state, "Aggressive")


def test_failed_source_cannot_be_cited_by_a_valid_vote():
    state, guard = complete_debate()
    state["analyst_quality"]["market"]["status"] = "missing"
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNAVAILABLE"):
        Stage3Voting(guard, VoteModel())._ballot(
            {"action": "Buy", "reasoning": "Supplied claim", "evidence_fields": ["market_report"]},
            state, "Aggressive")


def test_partial_evidence_needs_an_independent_ok_report():
    state, guard = complete_debate()
    state["analyst_quality"]["news"]["status"] = "partial"
    voting = Stage3Voting(guard, VoteModel())
    ballot = {"action": "Buy", "reasoning": "Corroborated reports", "evidence_fields": ["news_report"]}
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNCORROBORATED"):
        voting._ballot(ballot, state, "Aggressive")
    ballot["evidence_fields"].append("market_report")
    assert voting._ballot(ballot, state, "Aggressive")["action"] == "Buy"


def test_considered_hold_is_allowed_without_manufacturing_evidence():
    state, guard = complete_debate()
    ballot = {"action": "Hold", "reasoning": "Evidence is insufficient for a direction", "evidence_fields": []}
    assert Stage3Voting(guard, VoteModel())._ballot(ballot, state, "Neutral")["action"] == "Hold"


def test_direction_change_is_retained_for_portfolio_review_without_reusing_levels():
    state, guard = complete_debate()
    original = state["trader_investment_plan"]
    voting = Stage3Voting(guard, VoteModel(votes=dict.fromkeys(ROLES, "Sell")))
    for role in ROLES:
        state.update(voting.node(role)(state))
    update = voting.finalize(state)
    assert "final_rating" not in update and "final_trade_decision" not in update
    state.update(update)
    state.update(voting.handoff(state))
    assert state["stage3_vote"]["initial_trader_plan"] == original
    assert state["stage3_vote"]["requires_portfolio_review"] is True
    assert state["trader_investment_plan"].startswith("**Action**: Sell")


def test_handoff_without_finalization_is_rejected():
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel())
    for role in ROLES:
        state.update(voting.node(role)(state))
    with pytest.raises(Stage3ContractError, match="VOTE_INCOMPLETE"):
        voting.handoff(state)


def test_noncontract_research_state_is_not_required_or_frozen_by_stage3():
    state, guard = complete_debate()
    state["research_state"] = {"manager_status": "degraded"}
    assert guard._control(state)[0]["status"] == "IN_PROGRESS"
    state["research_state"]["manager_status"] = "normal"
    assert guard._control(state)[0]["status"] == "IN_PROGRESS"


def test_healthy_unchanged_direction_does_not_create_an_unsupported_review_dependency():
    state, guard = complete_debate()
    voting = Stage3Voting(guard, VoteModel())
    for role in ROLES:
        state.update(voting.node(role)(state))
    state.update(voting.finalize(state))
    assert state["stage3_vote"]["requires_portfolio_review"] is False
    assert "**Portfolio Review Required**: No" in state["trader_investment_plan"]
    assert voting.handoff(state)["stage3_control"]["status"] == "READY"


def test_unchanged_direction_preserves_the_initial_proposal_guidance():
    state, guard = complete_debate()
    original = state["trader_investment_plan"]
    voting = Stage3Voting(guard, VoteModel())
    for role in ROLES:
        state.update(voting.node(role)(state))
    state.update(voting.finalize(state))
    assert state["trader_investment_plan"].startswith(original)
    assert "Vote Confirmation" in state["trader_investment_plan"]
    assert voting.handoff(state)["stage3_control"]["status"] == "READY"
