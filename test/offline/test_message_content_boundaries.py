"""Visible content survives S1, S2, S3 and S4 without losing message metadata."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableLambda

from tradingagents.agents.analysts.turn import WRAP_UP, _as_text, take_turn
from tradingagents.agents.managers.portfolio_manager import create_portfolio_manager
from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.research_support.research_state import (
    build_research_state,
    record_opening,
)
from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.agents.structured import invoke_structured_or_freetext
from tradingagents.dataflows.config import run_config
from tradingagents.graph.propagation import Propagator
from tradingagents.llm_clients.base_client import normalize_content
from tradingagents.message_content import copy_visible_message, extract_visible_text
from tradingagents.reliability import fallback_recording_scope

VISIBLE = "Visible argument from the supplied evidence"
PLAN = "Recommendation: Hold\nRationale: Supplied evidence reviewed\nStrategic Actions: Reassess"
DECISION = "Rating: Hold\nExecutive Summary: Reassess\nInvestment Thesis: Supplied evidence reviewed"


def blocks(text):
    return [
        {"type": "reasoning", "reasoning": "PRIVATE_REASONING_MARKER"},
        {"type": "thinking", "text": "PRIVATE_THINKING_MARKER"},
        {"type": "tool_use", "name": "PRIVATE_TOOL_MARKER"},
        {"type": "text", "text": text[:len(text) // 2]},
        {"type": "output_text", "text": text[len(text) // 2:]},
    ]


def state():
    value = Propagator().create_initial_state("SYMBOL", "AS_OF")
    value.update(investment_plan=PLAN, trader_investment_plan="Action: Hold\nReasoning: Reassess")
    for field in ("market_report", "sentiment_report", "news_report", "fundamentals_report"):
        value[field] = "Supplied report material"
    return value


class ReplyModel:
    def __init__(self, content):
        self.reply = AIMessage(content=deepcopy(content), id="RESPONSE-ID")
        self.calls = 0

    def with_structured_output(self, schema):
        raise NotImplementedError("Local visible-content provider")

    def invoke(self, prompt):
        self.calls += 1
        return self.reply


@pytest.mark.parametrize("content,expected", [
    ("  Plain text\n", "  Plain text\n"),
    (["First", " second"], "First second"),
    ([{"type": "text", "text": "First "}, {"type": "output_text", "text": "second"}], "First second"),
    (blocks(VISIBLE), VISIBLE),
    ([], ""),
    ([{"type": "reasoning", "reasoning": "PRIVATE"}], ""),
    ([{"type": "tool_use", "name": "tool"}], ""),
    ([{"type": "text", "text": "   "}], ""),
    ([{"type": "text", "text": None}], ""),
    ([{"type": "text", "text": "Visible"}, {"type": "output_text", "text": 7}], ""),
    ([{"type": "text", "text": "Visible"}, None], ""),
    ({"type": "text", "text": "Not a content list"}, ""),
    (None, ""),
])
def test_shared_content_contract_is_pure_and_never_uses_repr(content, expected):
    original = deepcopy(content)
    assert extract_visible_text(content) == expected
    assert content == original


@pytest.mark.parametrize("normalizer", [copy_visible_message, normalize_content])
def test_ai_message_copy_preserves_protocol_fields_and_source(normalizer):
    source = AIMessage(
        content=blocks(VISIBLE), id="ORIGINAL-ID", name="provider",
        tool_calls=[{"name": "lookup", "args": {"symbol": "SYMBOL"}, "id": "CALL-ID"}],
        additional_kwargs={"reasoning_content": "ROUNDTRIP_REASONING", "provider_field": "retained"},
        response_metadata={"finish_reason": "tool_calls", "provider": "local"},
        usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
    )
    original = deepcopy(source)
    result = normalizer(source)
    assert result is not source
    assert result.content == VISIBLE
    assert result.model_dump(exclude={"content"}) == source.model_dump(exclude={"content"})
    assert source == original


def test_non_pydantic_response_copy_retains_attributes_without_source_mutation():
    source = SimpleNamespace(content=blocks(VISIBLE), id="ID", tool_calls=[{"id": "CALL"}],
                             additional_kwargs={"reasoning_content": "ROUNDTRIP"})
    before = deepcopy(source)
    result = copy_visible_message(source)
    assert result is not source
    assert result.content == VISIBLE
    assert result.id == source.id and result.tool_calls == source.tool_calls
    assert result.additional_kwargs == source.additional_kwargs
    assert source == before


@pytest.mark.parametrize("factory,role", [
    (create_bull_researcher, "Bull"), (create_bear_researcher, "Bear"),
])
@pytest.mark.parametrize("enhanced", [False, True])
def test_researcher_history_contains_visible_text_only(factory, role, enhanced):
    """Plain debate turns retain visible text in legacy and enhanced modes."""
    value = state()
    if enhanced:
        # Enhanced first turns validate opening claims. Exercise the subsequent
        # prose route after both openings, retaining the shared brief snapshot.
        snapshot = build_research_state(value)
        for analyst in ("bull", "bear"):
            snapshot = record_opening(snapshot, analyst)
        value["research_state"] = snapshot
        bull_opening = "Bull Analyst: Earlier visible bull case"
        bear_opening = "Bear Analyst: Earlier visible bear case"
        value["investment_debate_state"].update(
            history=f"{bull_opening}\n{bear_opening}",
            bull_history=bull_opening,
            bear_history=bear_opening,
            current_response=bear_opening,
            count=2,
        )
    original = deepcopy(value)
    model = ReplyModel(blocks(VISIBLE))
    with run_config({"research_enabled": enhanced}):
        result = factory(model)(value)
    research = result["investment_debate_state"]
    assert "PRIVATE_" not in research["history"]
    assert model.calls == 1
    assert model.reply.content == blocks(VISIBLE)
    assert value == original
    if enhanced:
        # The cross turn runs through the validated claim path. A plain block
        # reply is not a claims envelope, so it is rejected and replaced by a
        # neutral summary: no raw prose (and no private markers) enters history.
        assert research["current_response"].startswith(f"{role} Analyst: ")
        assert VISIBLE not in research["history"]
        assert "PRIVATE_" not in research["current_response"]
        assert result["research_state"] != original["research_state"]
    else:
        assert research["current_response"] == f"{role} Analyst: {VISIBLE}"


def test_public_structured_fallback_returns_text_and_records_one_switch():
    model = ReplyModel(blocks(VISIBLE))
    records = []
    with fallback_recording_scope(records.append):
        result = invoke_structured_or_freetext(None, model, "Local prompt", str, "Local actor")
    assert result == VISIBLE
    assert model.calls == 1 and len(records) == 1
    assert model.reply.content == blocks(VISIBLE)


@pytest.mark.parametrize("enhanced", [False, True])
def test_research_manager_both_text_routes_accept_visible_plan_blocks(enhanced):
    model = ReplyModel(blocks(PLAN))
    value = state()
    original = deepcopy(value)
    records = []
    with run_config({"research_enabled": enhanced}), fallback_recording_scope(records.append):
        update = create_research_manager(model)(value)
    assert "**Recommendation**: Hold" in update["investment_plan"] if enhanced else "Recommendation: Hold" in update["investment_plan"]
    assert "PRIVATE_" not in update["investment_plan"]
    assert model.calls == 1 and len(records) == 1
    assert value == original


@pytest.mark.parametrize("content", [[], [{"type": "reasoning", "reasoning": "PRIVATE"}],
                                     [{"type": "text", "text": None}]])
def test_enabled_research_manager_uses_its_existing_budget_for_empty_visible_text(content):
    model = ReplyModel(content)
    records = []
    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        update = create_research_manager(model)(state())
    assert "**Recommendation**: Hold" in update["investment_plan"]
    assert "could not be validated" in update["investment_plan"]
    assert "PRIVATE" not in update["investment_plan"]
    assert model.calls == 2 and len(records) == 1


@pytest.mark.parametrize("content,rating", [(blocks(DECISION), "Hold"), ([], "REVIEW"),
                                           ([{"type": "reasoning", "reasoning": "Rating: Sell"}], "REVIEW")])
def test_portfolio_fallback_parses_only_visible_text_and_keeps_its_record(content, rating):
    model = ReplyModel(content)
    records = []
    with fallback_recording_scope(records.append):
        update = create_portfolio_manager(model)(state())
    assert update["final_rating"] == rating
    assert update["final_trade_decision"] == extract_visible_text(content)
    assert model.calls == 1 and len(records) == 1


class AnalystReply(RunnableLambda):
    def __init__(self, message):
        self.message = message
        self.calls = 0
        self.binds = 0
        super().__init__(self.supply)

    def supply(self, prompt):
        self.calls += 1
        return self.message

    def bind_tools(self, tools):
        self.binds += 1
        return self


def analyst_prompt():
    return ChatPromptTemplate.from_messages([
        ("system", "Analyst tools: {tool_names}"), MessagesPlaceholder("messages"),
    ]).partial(tool_names="lookup")


@pytest.mark.parametrize("wrap_up", [False, True])
@pytest.mark.parametrize("content,expected", [(blocks(VISIBLE), VISIBLE), ([], ""),
                                             ([{"type": "reasoning", "reasoning": "PRIVATE"}], "")])
def test_analyst_turn_normalizes_report_and_message_without_mutating_source(wrap_up, content, expected):
    reply = AIMessage(content=content, id="ANALYST-ID", additional_kwargs={"source": "retained"},
                      usage_metadata={"input_tokens": 2, "output_tokens": 1, "total_tokens": 3})
    original = deepcopy(reply)
    model = AnalystReply(reply)
    history = [HumanMessage(content=WRAP_UP if wrap_up else "Review supplied evidence")]
    result, report = take_turn(analyst_prompt(), model, (), history)
    assert report == expected and result.content == expected
    assert result.model_dump(exclude={"content"}) == reply.model_dump(exclude={"content"})
    assert reply == original
    assert model.calls == 1 and model.binds == (0 if wrap_up else 1)


def test_analyst_tool_call_survives_normalization_while_report_stays_empty():
    reply = AIMessage(content=blocks(VISIBLE), id="ANALYST-ID",
                      tool_calls=[{"name": "lookup", "id": "TOOL-ID", "args": {}}],
                      additional_kwargs={"reasoning_content": "ROUNDTRIP"})
    original = deepcopy(reply)
    result, report = take_turn(analyst_prompt(), AnalystReply(reply), (), [HumanMessage(content="Review")])
    assert report == ""
    assert result.content == VISIBLE
    assert result.tool_calls == reply.tool_calls
    assert result.id == reply.id and result.additional_kwargs == reply.additional_kwargs
    assert reply == original


def test_wrap_up_history_keeps_visible_prose_and_tool_results_without_private_blocks():
    source = AIMessage(content=blocks(VISIBLE), id="HISTORY-ID")
    called = AIMessage(content=blocks("Tool introduction"),
                       tool_calls=[{"name": "lookup", "id": "CALL", "args": {}}])
    returned = ToolMessage(content=blocks("Returned material"), tool_call_id="CALL", name="lookup")
    original = deepcopy([source, called, returned])
    written = _as_text([source, called, returned])
    assert written[0].content == VISIBLE and written[0].id == "HISTORY-ID"
    assert "Tool introduction" in written[1].content and "[Called lookup" in written[1].content
    assert all("PRIVATE_" not in str(message.content) for message in written)
    assert "Returned material" in written[2].content
    assert [source, called, returned] == original
