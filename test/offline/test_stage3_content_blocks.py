"""Visible response content and unambiguous JSON ballots at the real factories."""

import json
from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage

from tradingagents.agents.risk_mgmt.aggressive_debator import create_aggressive_debator
from tradingagents.agents.risk_mgmt.conservative_debator import create_conservative_debator
from tradingagents.agents.risk_mgmt.neutral_debator import create_neutral_debator
from tradingagents.agents.stage3_guard import ROLES, Stage3ContractError, Stage3Guard
from tradingagents.agents.stage3_text import visible_text
from tradingagents.agents.stage3_voting import Stage3Voting
from tradingagents.agents.trader.trader import create_trader
from tradingagents.graph.propagation import Propagator

FACTORIES = dict(zip(ROLES, (create_aggressive_debator,
                            create_conservative_debator,
                            create_neutral_debator), strict=True))
PROPOSAL = "Action: Buy\nReasoning: The supplied report channels support further review"
BALLOT = json.dumps({"action": "Buy", "reasoning": "Compare the supplied report channels",
                     "evidence_fields": ["market_report", "news_report"]})


class OneReplyModel:
    def __init__(self, content):
        self.content = content
        self.calls = 0

    def with_structured_output(self, schema):
        raise NotImplementedError("This local model supplies message content")

    def invoke(self, prompt):
        self.calls += 1
        return AIMessage(content=deepcopy(self.content))


def input_state():
    state = Propagator().create_initial_state("SYMBOL", "AS_OF")
    state.update(investment_plan="Research plan for the supplied instrument",
                 market_report="Available technical observations",
                 news_report="Available news observations")
    return state


def before_role(role):
    state, guard = input_state(), Stage3Guard(1)
    state.update(guard.wrap_trader(create_trader(OneReplyModel(PROPOSAL)))(state))
    for previous in ROLES[:ROLES.index(role)]:
        node = FACTORIES[previous](OneReplyModel("Risk conditions remain under review"))
        state.update(guard.wrap_risk(node, previous)(state))
    return state, guard


def completed_debate():
    state, guard = before_role("Neutral")
    state.update(guard.wrap_risk(
        FACTORIES["Neutral"](OneReplyModel("Review both sets of risk conditions")), "Neutral",
    )(state))
    return state, guard


@pytest.mark.parametrize("content", [
    "", " \t\n", [], [{"type": "text", "text": "   "}],
    [{"type": "reasoning", "reasoning": "Internal reasoning"}],
    [{"type": "tool_use", "name": "external_lookup", "input": {}}],
    [{"type": "text", "text": None}],
])
@pytest.mark.parametrize("role", ROLES)
def test_empty_or_nonvisible_risk_response_never_commits_a_turn(content, role):
    state, guard = before_role(role)
    original = deepcopy(state)
    model = OneReplyModel(content)
    with pytest.raises(Stage3ContractError) as caught:
        guard.wrap_risk(FACTORIES[role](model), role)(state)
    assert caught.value.code == "RISK_ARGUMENT_EMPTY_OR_INVALID"
    assert caught.value.actor == role
    assert model.calls == 1
    assert state == original
    assert state["stage3_control"]["status"] == "IN_PROGRESS"


@pytest.mark.parametrize("role", ROLES)
def test_risk_history_contains_only_visible_text_from_mixed_content(role):
    state, guard = before_role(role)
    model = OneReplyModel([
        {"type": "reasoning", "reasoning": "PRIVATE_REASONING"},
        {"type": "text", "text": "Visible "},
        {"type": "tool_use", "name": "UNUSED_TOOL", "input": {}},
        {"type": "output_text", "text": "risk assessment"},
    ])
    update = guard.wrap_risk(FACTORIES[role](model), role)(state)
    speech = update["risk_debate_state"][f"current_{role.lower()}_response"]
    assert speech == f"{role} Analyst: Visible risk assessment"
    assert "PRIVATE_REASONING" not in update["risk_debate_state"]["history"]
    assert "UNUSED_TOOL" not in update["risk_debate_state"]["history"]
    assert model.calls == 1


@pytest.mark.parametrize("content", [
    [{"type": "text", "text": PROPOSAL}],
    ["Action:", " Buy\nReasoning: The supplied report channels support further review"],
    [{"type": "reasoning", "reasoning": "PRIVATE_REASONING"},
     {"type": "text", "text": PROPOSAL}],
])
def test_trader_accepts_visible_text_blocks_without_changing_the_message_contract(content):
    state, guard = input_state(), Stage3Guard(1)
    model = OneReplyModel(content)
    update = guard.wrap_trader(create_trader(model))(state)
    assert update["trader_investment_plan"] == PROPOSAL
    assert len(update["messages"]) == 1
    assert update["messages"][0].content == PROPOSAL
    assert update["stage3_control"]["trader_action"] == "Buy"
    assert model.calls == 1


@pytest.mark.parametrize("content", [[], [{"type": "reasoning", "reasoning": "No visible reply"}]])
def test_trader_does_not_turn_empty_content_blocks_into_a_proposal(content):
    state, guard = input_state(), Stage3Guard(1)
    model = OneReplyModel(content)
    with pytest.raises(Stage3ContractError, match="TRADER_PLAN_EMPTY"):
        guard.wrap_trader(create_trader(model))(state)
    assert model.calls == 1
    assert state.get("stage3_control") is None


@pytest.mark.parametrize("content", [
    BALLOT,
    "```json\n" + BALLOT + "\n```",
    "```json\r\n" + BALLOT + "\r\n```",
    "```JSON\n" + BALLOT + "\n```",
    " \n```JsOn \r\n" + BALLOT + "\r\n```\n ",
    [{"type": "text", "text": BALLOT}],
    [{"type": "reasoning", "reasoning": "PRIVATE_REASONING"},
     {"type": "text", "text": "```JSON\r\n" + BALLOT + "\r\n```"}],
])
def test_ballot_accepts_one_json_object_from_supported_visible_formats(content):
    state, guard = completed_debate()
    model = OneReplyModel(content)
    original = deepcopy(state)
    update = Stage3Voting(guard, model).node("Aggressive")(state)
    ballot = update["stage3_vote"]["ballots"]["Aggressive"]
    assert ballot == json.loads(BALLOT)
    assert model.calls == 1
    assert state == original


@pytest.mark.parametrize("content", [
    'Here is the ballot:\n```json\n' + BALLOT + '\n```',
    '```python\n' + BALLOT + '\n```',
    '```json\n' + BALLOT + '\n```\nextra text',
    BALLOT + '\n' + BALLOT,
    '{"action":"Buy","action":"Sell","reasoning":"Review the reports",'
    '"evidence_fields":["market_report","news_report"]}',
    '{"action":"Buy","reasoning":"First reason","reasoning":"Second reason",'
    '"evidence_fields":["market_report","news_report"]}',
    '{"action":"Buy","reasoning":"Review the reports",'
    '"evidence_fields":["market_report","news_report"],'
    '"evidence_fields":["news_report","market_report"]}',
    [],
    [{"type": "reasoning", "reasoning": "No JSON response"}],
])
def test_ambiguous_or_nonvisible_ballots_do_not_commit_or_retry(content):
    state, guard = completed_debate()
    original = deepcopy(state)
    model = OneReplyModel(content)
    with pytest.raises(Stage3ContractError, match="VOTE_OUTPUT_INVALID"):
        Stage3Voting(guard, model).node("Aggressive")(state)
    assert model.calls == 1
    assert state == original
    assert state.get("stage3_vote") is None


@pytest.mark.parametrize("content", [None, 0, {}, [None], [{"type": "text", "text": 0}]])
def test_nontext_values_are_not_stringified(content):
    with pytest.raises(Stage3ContractError, match="RISK_ARGUMENT_EMPTY_OR_INVALID"):
        visible_text(content, actor="Neutral", code="RISK_ARGUMENT_EMPTY_OR_INVALID")


def test_terminal_failure_still_propagates_unchanged_without_a_retry():
    state, guard = before_role("Aggressive")
    error = TimeoutError("Terminal model timeout")

    class FailingModel(OneReplyModel):
        def invoke(self, prompt):
            self.calls += 1
            raise error

    model = FailingModel("")
    with pytest.raises(TimeoutError) as caught:
        guard.wrap_risk(FACTORIES["Aggressive"](model), "Aggressive")(state)
    assert caught.value is error
    assert model.calls == 1


@pytest.mark.parametrize(("proposal", "action"), [
    pytest.param("- **Action**: Buy\n- **Reasoning**: Valuation supports entry.",
                 "Buy", id="prompt-bullet"),
    pytest.param("* **Action:** Hold\n* **Reasoning**: Await more data.",
                 "Hold", id="asterisk-bullet"),
    pytest.param("+ FINAL TRANSACTION PROPOSAL: **SELL**", "Sell", id="plus-bullet-final"),
    pytest.param("Action: Buy\n- FINAL TRANSACTION PROPOSAL: **BUY**",
                 "Buy", id="matching-declarations"),
    pytest.param("**Action**: Sell\n- **Reasoning**: The rejected alternative was Action: Buy.",
                 "Sell", id="action-in-reasoning"),
    pytest.param("Hold\nReasoning: Await the next report.", "Hold", id="bare-first-line"),
])
def test_trader_preserves_an_unambiguous_visible_action_declaration(proposal, action):
    state = input_state()
    model = OneReplyModel(proposal)

    update = Stage3Guard(1).wrap_trader(create_trader(model))(state)

    assert update["stage3_control"]["trader_action"] == action
    assert update["trader_investment_plan"] == proposal
    assert [message.content for message in update["messages"]] == [proposal]
    assert model.calls == 1


@pytest.mark.parametrize("proposal", [
    pytest.param("- **Action**: Sell\nFINAL TRANSACTION PROPOSAL: **BUY**",
                 id="bullet-action-conflicts-with-final"),
    pytest.param("Action: Buy\n* **Action:** Sell", id="plain-action-conflicts-with-bullet"),
    pytest.param("Hold\n+ FINAL TRANSACTION PROPOSAL: **SELL**",
                 id="bare-action-conflicts-with-bullet-final"),
    pytest.param("- **Action**: Overweight\nFINAL TRANSACTION PROPOSAL: **BUY**",
                 id="invalid-bulleted-action"),
    pytest.param("Action: Buy\n- **FINAL TRANSACTION PROPOSAL**:", id="blank-bulleted-final"),
    pytest.param("- **Reasoning**: My preferred Action: Buy is still uncertain.",
                 id="reasoning-without-declaration"),
])
def test_trader_rejects_invalid_or_conflicting_visible_action_declarations(proposal):
    state = input_state()
    before = deepcopy(state)
    model = OneReplyModel(proposal)

    with pytest.raises(Stage3ContractError, match="TRADER_ACTION_INVALID"):
        Stage3Guard(1).wrap_trader(create_trader(model))(state)

    assert state == before
    assert model.calls == 1
