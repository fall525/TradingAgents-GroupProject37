"""Synthetic quality-envelope integration, without live providers or markets."""

from copy import deepcopy
from types import SimpleNamespace
from typing import Annotated

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage

from tradingagents.agents.risk_mgmt.aggressive_debator import create_aggressive_debator
from tradingagents.agents.risk_mgmt.conservative_debator import create_conservative_debator
from tradingagents.agents.risk_mgmt.neutral_debator import create_neutral_debator
from tradingagents.agents.schemas import TraderAction, TraderProposal
from tradingagents.agents.stage3_guard import (
    RISK_TEXT_FIELDS,
    ROLES,
    Stage3ContractError,
    Stage3Guard,
)
from tradingagents.agents.stage3_quality import (
    REPORT_KEYS,
    quality_fingerprint,
    quality_statuses,
    render_stage3_quality_summary,
    report_for_stage3,
)
from tradingagents.agents.trader.trader import create_trader
from tradingagents.graph import setup
from tradingagents.graph.conditional_logic import ConditionalLogic
from tradingagents.graph.propagation import Propagator


def sample_state():
    return {
        **Propagator().create_initial_state("SYMBOL", "AS_OF"),
        "investment_plan": "Rendered upstream research plan",
        **{key: f"{analyst} supplied evidence" for analyst, key in REPORT_KEYS.items()},
    }


def envelope(state, analyst, status="ok", findings=None):
    return {
        "schema_version": "1.0", "analyst": analyst,
        "symbol": state["company_of_interest"], "trade_date": state["trade_date"],
        "status": status, "report_md": state[REPORT_KEYS[analyst]],
        "claims": {}, "coverage": {}, "provenance": [],
        "findings": findings or [], "metrics": {}, "generated_at": "GENERATED",
    }


def qualified_state(status="ok"):
    state = sample_state()
    state["analyst_quality"] = {key: envelope(state, key, status) for key in REPORT_KEYS}
    return state


@pytest.mark.parametrize("status", ["ok", "partial", "missing", "unknown"])
def test_status_is_consumed_without_changing_the_original_report(status):
    state = qualified_state(status)
    before = deepcopy(state)
    assert quality_statuses(state) == dict.fromkeys(REPORT_KEYS, status)
    report = report_for_stage3(state, "market")
    assert ("supplied evidence" not in report) == (status == "missing")
    assert bool(render_stage3_quality_summary(state)) == (status != "ok")
    assert state == before


@pytest.mark.parametrize("value", [None, {}, [], "unavailable"])
def test_absent_or_malformed_root_is_unknown_and_does_not_crash(value):
    state = sample_state()
    state["analyst_quality"] = value
    assert set(quality_statuses(state).values()) == {"unknown"}
    assert isinstance(render_stage3_quality_summary(state), str)
    assert isinstance(quality_fingerprint(state), str)


def test_no_metadata_preserves_legacy_context_without_claiming_health():
    state = sample_state()
    assert report_for_stage3(state, "market") == state["market_report"]
    assert render_stage3_quality_summary(state) == ""
    assert set(quality_statuses(state).values()) == {"unknown"}


@pytest.mark.parametrize("field", ["schema_version", "analyst", "symbol", "trade_date", "report_md"])
def test_mismatched_envelope_is_unknown_and_report_is_excluded(field):
    state = qualified_state()
    state["analyst_quality"]["market"][field] = "MISMATCH"
    assert quality_statuses(state)["market"] == "unknown"
    assert "supplied evidence" not in report_for_stage3(state, "market")
    assert "identity mismatch" in render_stage3_quality_summary(state)


@pytest.mark.parametrize("field,value", [
    ("status", "healthy"), ("status", []), ("findings", None),
    ("findings", ["bad"]), ("findings", [{"severity": "invalid"}]),
])
def test_invalid_consumed_fields_are_excluded(field, value):
    state = qualified_state()
    state["analyst_quality"]["market"][field] = value
    assert quality_statuses(state)["market"] == "unknown"
    assert "supplied evidence" not in report_for_stage3(state, "market")


def test_report_level_error_excludes_the_whole_report():
    state = qualified_state()
    state["analyst_quality"]["market"]["findings"] = [
        {"id": "D-4", "severity": "error", "message": "An unsupported report claim", "evidence": {}}
    ]
    assert quality_statuses(state)["market"] == "missing"
    assert "supplied evidence" not in report_for_stage3(state, "market")
    # The upstream envelope is retained exactly, including its declared status.
    assert state["analyst_quality"]["market"]["status"] == "ok"


def test_warning_restricts_a_declared_ok_report():
    state = qualified_state()
    state["analyst_quality"]["market"]["findings"] = [{"severity": "warn"}]
    assert quality_statuses(state)["market"] == "partial"
    assert "requires corroboration" in report_for_stage3(state, "market")


def test_social_is_a_selection_key_and_not_an_envelope_alias():
    state = qualified_state()
    state["analyst_quality"]["social"] = state["analyst_quality"].pop("sentiment")
    assert quality_statuses(state)["sentiment"] == "unknown"


def test_summary_does_not_interpolate_arbitrary_finding_text():
    state = qualified_state()
    state["analyst_quality"]["news"]["findings"] = [
        {"severity": "warn", "message": "UNTRUSTED_TEXT" * 1000}
    ]
    summary = render_stage3_quality_summary(state)
    assert "UNTRUSTED_TEXT" not in summary
    assert "sole basis" in summary
    assert len(summary) < 1800


def test_fingerprint_includes_provenance_and_absence():
    state = qualified_state()
    initial = quality_fingerprint(state)
    state["analyst_quality"]["market"]["provenance"].append({"tool": "SOURCE"})
    assert quality_fingerprint(state) != initial
    absent = sample_state()
    empty = {**absent, "analyst_quality": {}}
    assert quality_fingerprint(absent) != quality_fingerprint(empty)


def test_non_json_metadata_is_not_promoted_to_ok():
    state = sample_state()
    state["analyst_quality"] = {"market": object()}
    assert quality_statuses(state)["market"] == "unknown"
    assert len(quality_fingerprint(state)) == 64


class CaptureModel:
    def __init__(self, mode="structured"):
        self.mode = mode
        self.prompts = []

    def with_structured_output(self, schema):
        if self.mode == "plain":
            raise NotImplementedError("scripted plain path")
        def invoke(prompt):
            self.prompts.append(prompt)
            if self.mode == "fallback":
                raise OutputParserException("scripted structured parse miss")
            return TraderProposal(action=TraderAction.HOLD, reasoning="Available evidence reviewed")
        return SimpleNamespace(invoke=invoke)

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return AIMessage(content="Action: Hold\nReasoning: Available evidence reviewed")


@pytest.mark.parametrize("mode", ["structured", "plain", "fallback"])
def test_trader_both_paths_receive_quality_and_exclude_failed_technical_report(mode):
    state = qualified_state()
    state["analyst_quality"]["market"]["status"] = "missing"
    state["analyst_quality"]["market"]["findings"] = [{"id": "D-2", "severity": "error"}]
    model = CaptureModel(mode)
    create_trader(model)(state)
    assert model.prompts
    for prompt in model.prompts:
        text = str(prompt)
        assert "Analyst evidence quality" in text
        assert "market supplied evidence" not in text
        assert "Ground concrete price levels" not in text
        assert "Missing or excluded" in text


@pytest.mark.parametrize("factory", [
    create_aggressive_debator, create_conservative_debator, create_neutral_debator,
])
def test_each_risk_factory_receives_quality_and_retains_update_shape(factory):
    state = qualified_state()
    state["analyst_quality"]["news"]["status"] = "missing"
    state["trader_investment_plan"] = "Action: Hold\nReasoning: Supplied proposal"
    model = CaptureModel()
    result = factory(model)(state)
    text = str(model.prompts[-1])
    assert "Analyst evidence quality" in text
    assert "news supplied evidence" not in text
    assert set(result) == {"risk_debate_state"}
    assert set(result["risk_debate_state"]) == {*RISK_TEXT_FIELDS, "count"}


def test_guard_freezes_quality_and_catches_changes_before_a_risk_call():
    state = qualified_state("partial")
    guard = Stage3Guard(1)
    state.update(guard.wrap_trader(create_trader(CaptureModel()))(state))
    assert state["stage3_control"]["quality_status"] == dict.fromkeys(REPORT_KEYS, "partial")
    state["analyst_quality"]["news"]["status"] = "missing"
    model = CaptureModel()
    with pytest.raises(Stage3ContractError) as caught:
        guard.wrap_risk(create_aggressive_debator(model), "Aggressive")(state)
    assert caught.value.code == "ANALYST_QUALITY_CHANGED"
    assert not model.prompts


def install_producer_quality_contract(monkeypatch):
    """Use the real producer contract, or model it on an older isolated baseline."""
    if "analyst_quality" in setup.AgentState.__annotations__:
        return

    def merge_quality(left, right):
        return {**(left or {}), **(right or {})}

    class ProducerState(setup.AgentState):
        analyst_quality: Annotated[dict, merge_quality]

    original_typed_dict = setup.TypedDict

    def producer_output(name, fields):
        return original_typed_dict(name, {**fields, "analyst_quality": dict})

    monkeypatch.setattr(setup, "AgentState", ProducerState)
    monkeypatch.setattr(setup, "TypedDict", producer_output)


def test_real_graph_exports_and_merges_quality_from_parallel_analysts(monkeypatch):
    # Data-quality missing is a returned report, not a caught runtime exception.
    install_producer_quality_contract(monkeypatch)
    from test_stage3_graph import ScriptedStage3Model

    def factory(analyst, status):
        def node(state):
            report = "NO_DATA_AVAILABLE: source unavailable" if status == "missing" else "Available evidence"
            updated = {**state, REPORT_KEYS[analyst]: report}
            findings = []
            return {
                REPORT_KEYS[analyst]: report,
                "analyst_quality": {analyst: envelope(updated, analyst, status, findings)},
                "messages": [AIMessage(content=report)],
            }
        return lambda llm: node
    monkeypatch.setattr(setup, "create_market_analyst", factory("market", "ok"))
    monkeypatch.setattr(setup, "create_news_analyst", factory("news", "missing"))
    model = ScriptedStage3Model()
    logic = ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1)
    graph = setup.GraphSetup(model, model, logic, 1).setup_graph(["market", "news"]).compile()
    result = graph.invoke(sample_state())
    assert set(result["analyst_quality"]) == {"market", "news"}
    assert result["stage3_control"]["quality_status"]["market"] == "ok"
    assert result["stage3_control"]["quality_status"]["news"] == "missing"
    assert result["stage3_control"]["status"] == "READY"
    assert result["stage3_control"]["turn_roles"] == list(ROLES)
    assert model.calls["PortfolioDecision"] == 1
    assert result["news_report"].startswith("NO_DATA_AVAILABLE:")
