"""Exercise the guarded route in real LangGraph with scripted model replies."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from tradingagents.agents.schemas import (
    PortfolioDecision,
    PortfolioRating,
    ResearchPlan,
    TraderAction,
    TraderProposal,
)
from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError
from tradingagents.graph import setup
from tradingagents.graph.conditional_logic import ConditionalLogic
from tradingagents.graph.propagation import Propagator


class ScriptedStage3Model:
    def __init__(self, *, empty_role=None, fail_once_role=None):
        self.empty_role = empty_role
        self.fail_once_role = fail_once_role
        self.calls = Counter()

    def with_structured_output(self, schema):
        def invoke(prompt):
            self.calls[schema.__name__] += 1
            outputs = {
                ResearchPlan: ResearchPlan(
                    recommendation=PortfolioRating.BUY,
                    rationale="Supplied research supports the direction",
                    strategic_actions="Apply the proposal to the caller's situation",
                ),
                TraderProposal: TraderProposal(
                    action=TraderAction.BUY,
                    reasoning="Supplied research and technical evidence support this proposal",
                ),
                PortfolioDecision: PortfolioDecision(
                    rating=PortfolioRating.BUY,
                    executive_summary="Consider the complete guarded handoff",
                    investment_thesis="All risk viewpoints have been considered",
                ),
            }
            return outputs[schema]
        return SimpleNamespace(invoke=invoke)

    def invoke(self, prompt):
        role = next((role for role in ROLES if f"{role} Risk Analyst" in str(prompt)), "Researcher")
        self.calls[role] += 1
        if role == self.fail_once_role:
            self.fail_once_role = None
            raise RuntimeError("provider unavailable")
        content = "" if role == self.empty_role else "Argument grounded in the supplied reports"
        return AIMessage(content=content)


def workflow(monkeypatch, model, rounds=1):
    def market_node(state):
        return {"market_report": "Technical evidence supplied by the market analyst",
                "messages": [AIMessage(content="Market report complete")]}
    monkeypatch.setattr(setup, "create_market_analyst", lambda llm: market_node)
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=rounds)
    return setup.GraphSetup(model, model, logic, max_tool_rounds=1).setup_graph(["market"])


def state():
    return Propagator().create_initial_state(
        "SYMBOL", "AS_OF", instrument_context="Instrument identity supplied upstream",
    )


@pytest.mark.parametrize("rounds", [1, 2])
def test_real_graph_hands_off_only_after_all_roles(monkeypatch, rounds):
    model = ScriptedStage3Model()
    result = workflow(monkeypatch, model, rounds).compile().invoke(state())
    assert result["stage3_control"]["status"] == "READY"
    assert result["stage3_control"]["turn_roles"] == list(ROLES) * rounds
    assert result["risk_debate_state"]["count"] == len(ROLES) * rounds
    assert result["risk_debate_state"]["latest_speaker"] == "Judge"
    assert result["final_rating"] == "Buy"
    assert model.calls["PortfolioDecision"] == 1


@pytest.mark.parametrize("role", ROLES)
def test_empty_real_analyst_reply_never_reaches_the_manager(monkeypatch, role):
    model = ScriptedStage3Model(empty_role=role)
    graph = workflow(monkeypatch, model).compile()
    with pytest.raises(Stage3ContractError) as caught:
        graph.invoke(state())
    assert caught.value.code == "RISK_ARGUMENT_EMPTY_OR_INVALID"
    assert caught.value.actor == role
    assert model.calls["PortfolioDecision"] == 0


@pytest.mark.parametrize("rounds", [0, -1, True])
def test_invalid_round_budget_fails_before_model_calls(monkeypatch, rounds):
    model = ScriptedStage3Model()
    with pytest.raises(Stage3ContractError) as caught:
        workflow(monkeypatch, model, rounds)
    assert caught.value.code == "ROUND_LIMIT_INVALID"
    assert not model.calls


def test_every_risk_exit_passes_the_handoff_node(monkeypatch):
    graph = workflow(monkeypatch, ScriptedStage3Model()).compile().get_graph()
    risk_names = {f"{role} Analyst" for role in ROLES}
    assert "Stage 3 Handoff" in graph.nodes
    for name in risk_names:
        assert any(edge.source == name and edge.target == "Stage 3 Handoff" for edge in graph.edges)
        assert not any(edge.source == name and edge.target == "Portfolio Manager" for edge in graph.edges)


def test_real_checkpoint_resume_keeps_valid_speeches(monkeypatch):
    model = ScriptedStage3Model(fail_once_role="Conservative")
    graph = workflow(monkeypatch, model).compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "stage3-resume"}}
    with pytest.raises(RuntimeError, match="provider unavailable"):
        graph.invoke(state(), config)
    saved = graph.get_state(config).values
    assert saved["stage3_control"]["turn_roles"] == ["Aggressive"]
    assert saved["risk_debate_state"]["count"] == 1
    result = graph.invoke(None, config)
    assert result["stage3_control"]["status"] == "READY"
    assert result["stage3_control"]["turn_roles"] == list(ROLES)
    assert model.calls["TraderProposal"] == 1
    assert model.calls["Aggressive"] == 1
    assert model.calls["PortfolioDecision"] == 1
