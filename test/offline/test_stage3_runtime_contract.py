"""S3-AUDIT-1: callback, fallback and exception contracts for Stage 3.

Compatibility fixtures recover parser failures or an unsupported structured
result. Terminal provider failures must escape without invoking free text.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from pydantic import PrivateAttr
from test_stage3_compatibility import legacy_debate

from cli.stats_handler import StatsCallbackHandler
from tradingagents.agents import stage3_voting, structured
from tradingagents.agents.managers import portfolio_manager
from tradingagents.agents.schemas import PortfolioDecision, PortfolioRating, render_pm_decision
from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting
from tradingagents.agents.state import AgentState
from tradingagents.reliability import fallback_recording_scope

RECORDER = ContextVar("stage3_runtime_observer", default=None)


@contextmanager
def recorder_scope(records):
    token = RECORDER.set(records)
    try:
        yield
    finally:
        RECORDER.reset(token)


@pytest.fixture
def observed_shared_helper(monkeypatch):
    original = structured.invoke_structured_or_freetext

    def observed(structured_llm, plain_llm, prompt, render, agent_name):
        attempted = []
        final_target = None

        def invoke_plain(value):
            nonlocal final_target
            attempted.append("free_text")
            result = plain_llm.invoke(value)
            final_target = "free_text"
            return result

        def invoke_typed(value):
            attempted.append("structured")
            return structured_llm.invoke(value)

        typed = None if structured_llm is None else SimpleNamespace(invoke=invoke_typed)
        try:
            return original(typed, SimpleNamespace(invoke=invoke_plain), prompt, render, agent_name)
        finally:
            recorder = RECORDER.get()
            if recorder is not None and "free_text" in attempted:
                recorder.append({"component": "structured", "operation": agent_name,
                                 "configured_chain": ("structured", "free_text"),
                                 "attempted_targets": tuple(attempted),
                                 "final_target": final_target,
                                 "exhausted": final_target is None,
                                 "guarantee_degraded": True})

    monkeypatch.setattr(stage3_voting, "invoke_structured_or_freetext", observed)
    if hasattr(portfolio_manager, "invoke_structured_or_freetext"):
        monkeypatch.setattr(portfolio_manager, "invoke_structured_or_freetext", observed)
    return observed


class ContractChatModel(BaseChatModel):
    vote_mode: str = "structured"
    split_votes: bool = False
    _counts: dict = PrivateAttr(default_factory=dict)
    _failure: BaseException = PrivateAttr(default_factory=lambda: TimeoutError("provider failure"))

    @property
    def _llm_type(self):
        return "stage3-offline-runtime-contract"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        text = "\n".join(str(message.content) for message in messages)
        role = next((name for name in ROLES
                     if f"{name} Risk Analyst submitting one final ballot" in text), None)
        key = role or "Portfolio Manager"
        self._counts[key] = self._counts.get(key, 0) + 1
        if role:
            if self.vote_mode in {"exhausted", "terminal_failure"}:
                raise self._failure
            if self.vote_mode == "structured_fail" and self._counts[key] == 1:
                # The shared helper only recovers eligible format failures.
                raise OutputParserException("Structured ballot format was not valid")
            action = dict(zip(ROLES, ("Buy", "Sell", "Hold"), strict=True))[role] if self.split_votes else "Buy"
            result = RiskBallot(action=action, reasoning="Supplied report channels require review",
                                evidence_fields=["market_report", "news_report"]).model_dump_json()
            if self.vote_mode == "invalid_json":
                result = "invalid ballot text"
        else:
            decision = PortfolioDecision(rating=PortfolioRating.BUY,
                                         executive_summary="Complete handoff considered",
                                         investment_thesis="Review the advisory evidence")
            result = (render_pm_decision(decision) if self.vote_mode == "portfolio_fallback"
                      else "No completed rating" if self.vote_mode == "portfolio_unparseable"
                      else decision.model_dump_json())
        message = AIMessage(content=result, usage_metadata={"input_tokens": 2, "output_tokens": 3,
                                                          "total_tokens": 5})
        return ChatResult(generations=[ChatGeneration(message=message)])

    def with_structured_output(self, schema, **kwargs):
        if schema is PortfolioDecision and self.vote_mode in {"portfolio_fallback", "portfolio_unparseable"}:
            raise NotImplementedError("portfolio binding is not available")
        if schema is RiskBallot and self.vote_mode == "binding_auth_failure":
            raise PermissionError("provider authentication failure")
        if schema is RiskBallot and self.vote_mode == "binding_unsupported":
            raise NotImplementedError("binding is not available")

        def invoke(prompt):
            if schema is RiskBallot and self.vote_mode == "exhausted":
                return None
            result = self.invoke(prompt)
            if schema is RiskBallot and self.vote_mode in {"structured_miss", "invalid_json"}:
                return None
            return schema.model_validate_json(result.content)

        return RunnableLambda(invoke)


def graph_and_state(model):
    # A producer-owned quality reducer may initialize an empty channel.
    quality = {} if "analyst_quality" in AgentState.__annotations__ else "absent"
    state, guard = legacy_debate(quality)
    for index, message in enumerate(state["messages"]):
        message.id = f"seed-{index}"
    voting = Stage3Voting(guard, model)
    builder = StateGraph(AgentState)
    prior = START
    for role in ROLES:
        name = f"{role} Vote"
        builder.add_node(name, voting.node(role))
        builder.add_edge(prior, name)
        prior = name
    for name, node in [("Finalize", voting.finalize), ("Handoff", voting.handoff),
                       ("Portfolio", portfolio_manager.create_portfolio_manager(model))]:
        builder.add_node(name, node)
        builder.add_edge(prior, name)
        prior = name
    builder.add_edge(prior, END)
    return builder.compile(), state


@pytest.mark.parametrize("mode", ["structured", "binding_unsupported", "structured_miss", "structured_fail"])
@pytest.mark.parametrize("has_scope", [False, True])
def test_real_stage3_preserves_handoff_and_global_callbacks_with_optional_recorder(
    observed_shared_helper, mode, has_scope,
):
    model = ContractChatModel(vote_mode=mode)
    stats = StatsCallbackHandler()
    records = []
    with recorder_scope(records if has_scope else None):
        graph, state = graph_and_state(model)
        original = deepcopy(state)
        result = graph.invoke(state, {"callbacks": [stats]})
    assert state == original
    assert result["stage3_vote"]["status"] == "FINALIZED"
    assert result["stage3_control"]["status"] == "READY"
    assert result["final_rating"] == "Buy"
    assert result["final_trade_decision"]
    assert set(result["stage3_control"]["quality_status"].values()) == {"unknown"}
    assert "reliability" not in result and "recorder" not in result
    assert stats.get_stats()["llm_calls"] == (7 if mode in {"structured_miss", "structured_fail"} else 4)
    assert len(records) == (3 if has_scope and mode != "structured" else 0)
    for record in records:
        assert record["operation"] in {f"{role} Vote" for role in ROLES}
        assert record["final_target"] == "free_text"
        assert record["guarantee_degraded"] is True
        assert record["exhausted"] is False
        assert not set(record) & {"prompt", "response", "state", "reasoning"}
    assert RECORDER.get() is None


def test_free_text_failure_is_original_exception_and_never_a_portfolio_decision(observed_shared_helper):
    model = ContractChatModel(vote_mode="exhausted")
    records = []
    with recorder_scope(records):
        graph, state = graph_and_state(model)
        with pytest.raises(TimeoutError) as caught:
            graph.invoke(state)
    assert caught.value is model._failure
    assert "final_trade_decision" not in state
    assert "Portfolio Manager" not in model._counts
    assert len(records) == 1
    assert records[0]["exhausted"] is True
    assert records[0]["final_target"] is None
    assert "provider failure" not in str(records)


@pytest.mark.parametrize("failure", [TimeoutError("structured request timeout"),
                                     RuntimeError("structured provider failure")])
def test_terminal_structured_failure_propagates_without_fallback_or_portfolio_call(
    observed_shared_helper, monkeypatch, failure,
):
    """S3-AUDIT-1: runtime errors keep identity and do not select a recovery path."""
    model = ContractChatModel(vote_mode="terminal_failure")
    model._failure = failure
    records, fallback_calls = [], []
    monkeypatch.setattr(structured, "record_fallback", lambda **entry: fallback_calls.append(entry))
    with recorder_scope(records):
        graph, state = graph_and_state(model)
        original = deepcopy(state)
        with pytest.raises(type(failure)) as caught:
            graph.invoke(state)
    assert caught.value is failure
    assert state == original
    assert model._counts == {"Aggressive": 1}
    assert "Portfolio Manager" not in model._counts
    assert "final_trade_decision" not in state
    assert records == []
    assert fallback_calls == []


def test_invalid_free_text_is_a_contract_failure_even_if_transport_fallback_succeeded(observed_shared_helper):
    model = ContractChatModel(vote_mode="invalid_json")
    records = []
    with recorder_scope(records):
        graph, state = graph_and_state(model)
        with pytest.raises(Stage3ContractError) as caught:
            graph.invoke(state)
    assert caught.value.code == "VOTE_OUTPUT_INVALID"
    assert caught.value.status == "REVIEW"
    assert isinstance(caught.value, RuntimeError)
    assert "Portfolio Manager" not in model._counts
    assert "final_trade_decision" not in state
    assert records[0]["final_target"] == "free_text"
    assert records[0]["exhausted"] is False


def test_tie_is_an_exception_before_final_decision_not_a_completed_review_rating(observed_shared_helper):
    model = ContractChatModel(split_votes=True)
    graph, state = graph_and_state(model)
    with pytest.raises(Stage3ContractError) as caught:
        graph.invoke(state)
    assert caught.value.code == "VOTE_TIE"
    assert caught.value.status == "REVIEW"
    assert "final_trade_decision" not in state
    assert "Portfolio Manager" not in model._counts


def test_binding_authentication_failure_still_propagates_without_model_calls(observed_shared_helper):
    model = ContractChatModel(vote_mode="binding_auth_failure")
    records = []
    with recorder_scope(records), pytest.raises(PermissionError):
        graph_and_state(model)
    assert model._counts == {}
    assert records == []


def test_recorder_scope_does_not_leak_between_runs(observed_shared_helper):
    first, second = [], []
    for records in [first, None, second]:
        with recorder_scope(records):
            graph, state = graph_and_state(ContractChatModel(vote_mode="binding_unsupported"))
            graph.invoke(state)
    assert len(first) == len(second) == 3
    assert first is not second
    assert RECORDER.get() is None


@pytest.mark.parametrize("mode,rating", [("portfolio_fallback", "Buy"), ("portfolio_unparseable", "REVIEW")])
def test_current_portfolio_path_reports_its_helper_coverage_and_keeps_its_rating_contract(
    observed_shared_helper, mode, rating,
):
    model = ContractChatModel(vote_mode=mode)
    records = []
    stats = StatsCallbackHandler()
    with fallback_recording_scope(records.append):
        graph, state = graph_and_state(model)
        result = graph.invoke(state, {"callbacks": [stats]})
    assert result["final_rating"] == rating
    assert result["final_trade_decision"]
    assert stats.get_stats()["llm_calls"] == 4
    assert len(records) == 1
