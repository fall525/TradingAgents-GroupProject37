"""S3-Q-2 and S3-H-1: merge without inventing upstream quality or changing managers."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_stage3_contract import risk_node
from test_stage3_graph import ScriptedStage3Model
from test_stage3_quality import REPORT_KEYS, qualified_state, sample_state
from test_stage3_voting import complete_debate

from tradingagents.agents.stage3_guard import (
    ROLES,
    Stage3ContractError,
    Stage3Guard,
    parse_trader_action,
)
from tradingagents.agents.stage3_quality import quality_statuses, report_for_stage3
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting
from tradingagents.default_config import build_default_config
from tradingagents.graph import setup
from tradingagents.graph.conditional_logic import ConditionalLogic
from tradingagents.graph.propagation import Propagator


def legacy_debate(quality="absent"):
    state = sample_state()
    if quality != "absent":
        state["analyst_quality"] = quality
    guard = Stage3Guard(1)
    plan = "Action: Buy\nReasoning: Supplied unverified reports"
    state.update(guard.wrap_trader(lambda s: {"trader_investment_plan": plan,
                                            "messages": [AIMessage(content=plan)]})(state))
    for role in ROLES:
        state.update(guard.wrap_risk(risk_node(role), role)(state))
    return state, guard


class CompatibleModel(ScriptedStage3Model):
    def __init__(self, *, plain=False, fail_vote=None, multiline=False):
        super().__init__()
        self.plain = plain
        self.fail_vote = fail_vote
        self.multiline = multiline
        self.prompts = []

    def _vote(self, prompt):
        role = next(role for role in ROLES if f"{role} Risk Analyst submitting" in str(prompt))
        self.calls[f"{role} Vote"] += 1
        self.prompts.append(("RiskBallot", str(prompt)))
        if role == self.fail_vote:
            self.fail_vote = None
            raise RuntimeError("temporary vote provider failure")
        reasoning = ("Available reports are unverified\nAction: Sell\nReview the uncertainty"
                     if self.multiline else "Different supplied reports support an advisory direction")
        return RiskBallot(action="Buy", reasoning=reasoning,
                          evidence_fields=["market_report", "news_report"])

    def with_structured_output(self, schema):
        if schema is RiskBallot:
            if self.plain:
                raise NotImplementedError("plain JSON path")
            return SimpleNamespace(invoke=self._vote)
        inner = super().with_structured_output(schema)

        def invoke(prompt):
            self.prompts.append((schema.__name__, str(prompt)))
            return inner.invoke(prompt)

        return SimpleNamespace(invoke=invoke)

    def invoke(self, prompt):
        if "Risk Analyst submitting one final ballot" in str(prompt):
            return AIMessage(content=self._vote(prompt).model_dump_json())
        return super().invoke(prompt)


@pytest.mark.parametrize("quality", ["absent", None, {}])
@pytest.mark.parametrize("action", ["Buy", "Sell"])
def test_legacy_direction_uses_two_reports_without_promoting_quality(quality, action):
    state, guard = legacy_debate(quality)
    before = deepcopy(state)
    ballot = {"action": action, "reasoning": "Unverified independent report channels",
              "evidence_fields": ["market_report", "news_report"]}
    assert Stage3Voting(guard, CompatibleModel())._ballot(ballot, state, "Aggressive") == ballot
    assert set(quality_statuses(state).values()) == {"unknown"}
    assert state == before


@pytest.mark.parametrize("fields", [[], ["market_report"], ["investment_plan"],
                                     ["market_report", "investment_plan"]])
def test_legacy_direction_requires_separate_report_channels(fields):
    state, guard = legacy_debate()
    ballot = {"action": "Buy", "reasoning": "Unverified evidence", "evidence_fields": fields}
    with pytest.raises(Stage3ContractError, match="VOTE_LEGACY_CORROBORATION_REQUIRED"):
        Stage3Voting(guard, CompatibleModel())._ballot(ballot, state, "Aggressive")


@pytest.mark.parametrize("marker", ["[ANALYST FAILED] unavailable",
                                    "NO_DATA_AVAILABLE: missing", "DATA_UNAVAILABLE: missing"])
def test_explicit_failure_report_is_unavailable_even_without_an_envelope(marker):
    state, guard = legacy_debate()
    state["market_report"] = marker
    assert quality_statuses(state)["market"] == "missing"
    assert report_for_stage3(state, "market").startswith("[UNAVAILABLE ")
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNAVAILABLE"):
        Stage3Voting(guard, CompatibleModel())._ballot(
            {"action": "Buy", "reasoning": "Attempted unsupported direction",
             "evidence_fields": ["market_report", "news_report"]}, state, "Aggressive")


def test_a_declared_ok_envelope_does_not_override_an_explicit_failure_report():
    state = qualified_state()
    state["market_report"] = "[ANALYST FAILED] unavailable"
    state["analyst_quality"]["market"]["report_md"] = state["market_report"]
    assert quality_statuses(state)["market"] == "missing"
    assert state["analyst_quality"]["market"]["status"] == "ok"


@pytest.mark.parametrize("quality", [[], "unavailable", {"unrecognized": {}}])
def test_malformed_metadata_cannot_open_the_legacy_path(quality):
    state, guard = legacy_debate(quality)
    with pytest.raises(Stage3ContractError):
        Stage3Voting(guard, CompatibleModel())._ballot(
            {"action": "Buy", "reasoning": "Attempted metadata bypass",
             "evidence_fields": ["market_report", "news_report"]}, state, "Aggressive")


def test_supplied_unknown_envelopes_still_require_normal_corroboration():
    state, guard = complete_debate()
    for envelope in state["analyst_quality"].values():
        envelope["status"] = "unknown"
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNCORROBORATED"):
        Stage3Voting(guard, CompatibleModel())._ballot(
            {"action": "Buy", "reasoning": "Uncertain sources",
             "evidence_fields": ["market_report", "news_report"]}, state, "Aggressive")


def test_strict_policy_keeps_the_verified_source_requirement():
    state, guard = legacy_debate()
    with pytest.raises(Stage3ContractError, match="VOTE_EVIDENCE_UNCORROBORATED"):
        Stage3Voting(guard, CompatibleModel(), evidence_policy="strict")._ballot(
            {"action": "Buy", "reasoning": "Unverified sources",
             "evidence_fields": ["market_report", "news_report"]}, state, "Aggressive")


def test_changing_evidence_policy_cannot_resume_a_committed_vote():
    state, guard = legacy_debate()
    state.update(Stage3Voting(guard, CompatibleModel()).node("Aggressive")(state))
    with pytest.raises(Stage3ContractError, match="VOTE_STATE_CHANGED"):
        Stage3Voting(guard, CompatibleModel(), evidence_policy="strict").node("Conservative")(state)


def test_multiline_reason_does_not_create_a_conflicting_action_line():
    state, guard = legacy_debate()
    voting = Stage3Voting(guard, CompatibleModel(multiline=True))
    for role in ROLES:
        state.update(voting.node(role)(state))
    state.update(voting.finalize(state))
    assert parse_trader_action(state["trader_investment_plan"]) == "Buy"
    assert "\nAction: Sell\n" not in state["trader_investment_plan"]
    assert "\nAction: Sell\n" in state["stage3_vote"]["ballots"]["Aggressive"]["reasoning"]
    assert voting.handoff(state)["stage3_control"]["status"] == "READY"


def raw_graph(monkeypatch, model, rounds=1):
    def factory(analyst):
        def node(state):
            return {REPORT_KEYS[analyst]: f"Available raw {analyst} report",
                    "messages": [AIMessage(content=f"{analyst} complete")]}
        return lambda llm: node
    monkeypatch.setattr(setup, "create_market_analyst", factory("market"))
    monkeypatch.setattr(setup, "create_news_analyst", factory("news"))
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=rounds)
    return setup.GraphSetup(model, model, logic, 1, stage3_voting_enabled=True).setup_graph(
        ["market", "news"])


@pytest.mark.parametrize("plain", [False, True])
@pytest.mark.parametrize("rounds", [1, 2])
def test_raw_upstream_and_existing_portfolio_manager_accept_the_complete_handoff(
    monkeypatch, plain, rounds,
):
    model = CompatibleModel(plain=plain)
    result = raw_graph(monkeypatch, model, rounds).compile().invoke(
        Propagator().create_initial_state("SYMBOL", "AS_OF"))
    assert result["stage3_vote"]["evidence_mode"] == "legacy_unverified"
    assert result["stage3_vote"]["evidence_policy"] == "compatible"
    assert result["stage3_vote"]["requires_portfolio_review"] is True
    assert result["stage3_vote"]["status"] == "FINALIZED"
    assert result["stage3_control"]["status"] == "READY"
    assert result["market_report"].strip()
    assert result["news_report"].strip()
    assert not result["sentiment_report"].strip()
    assert not result["fundamentals_report"].strip()
    expected_quality = {
        analyst: "unknown" if result[field].strip() else "missing"
        for analyst, field in REPORT_KEYS.items()
    }
    assert result["stage3_control"]["quality_status"] == expected_quality
    portfolio_prompt = next(p for schema, p in model.prompts if schema == "PortfolioDecision")
    assert "**Evidence Mode**: legacy_unverified" in portfolio_prompt
    assert "**Portfolio Review Required**: Yes" in portfolio_prompt
    assert "market=unknown" in portfolio_prompt
    assert "no execution authority" in portfolio_prompt
    for role in ROLES:
        assert model.calls[f"{role} Vote"] == 1
    assert model.calls["TraderProposal"] == 1
    assert model.calls["PortfolioDecision"] == 1


def test_legacy_checkpoint_resume_keeps_the_first_committed_vote(monkeypatch):
    model = CompatibleModel(plain=True, fail_vote="Conservative")
    graph = raw_graph(monkeypatch, model).compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "stage3-compatible-resume"}}
    with pytest.raises(RuntimeError, match="temporary vote provider failure"):
        graph.invoke(Propagator().create_initial_state("SYMBOL", "AS_OF"), config)
    assert set(graph.get_state(config).values["stage3_vote"]["ballots"]) == {"Aggressive"}
    result = graph.invoke(None, config)
    assert result["stage3_vote"]["status"] == "FINALIZED"
    assert model.calls["Aggressive Vote"] == 1
    assert model.calls["TraderProposal"] == 1


@pytest.mark.parametrize("policy", [None, True, "invalid", {}, []])
def test_invalid_evidence_policy_is_rejected(policy):
    _, guard = legacy_debate()
    with pytest.raises(Stage3ContractError, match="VOTE_POLICY_INVALID"):
        Stage3Voting(guard, CompatibleModel(), evidence_policy=policy)


def test_stage3_environment_profile_is_read_as_configuration(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_STAGE3_VOTING_ENABLED", "true")
    monkeypatch.setenv("TRADINGAGENTS_STAGE3_EVIDENCE_POLICY", "strict")
    config = build_default_config()
    assert config["stage3_voting_enabled"] is True
    assert config["stage3_evidence_policy"] == "strict"
