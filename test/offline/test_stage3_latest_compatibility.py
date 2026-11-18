"""S3-Q-1/S3-H-1/S3-AUDIT-1: current producer and shared-helper boundaries."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.schemas import ResearchPlan, TraderAction, TraderProposal
from tradingagents.agents.stage3_guard import ROLES, Stage3Guard
from tradingagents.agents.stage3_quality import (
    REPORT_KEYS,
    quality_fingerprint,
    quality_statuses,
    report_for_stage3,
)
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting
from tradingagents.agents.state import _merge_analyst_quality
from tradingagents.agents.trader.trader import create_trader
from tradingagents.dataflows.config import run_config
from tradingagents.graph.propagation import Propagator
from tradingagents.guardrails.envelope import AnalystReportEnvelope, Finding
from tradingagents.guardrails.wrap import guard_analyst
from tradingagents.reliability import fallback_recording_scope


def producer_state(status="ok", findings=None):
    """Build real producer envelopes without a live analyst or market service."""
    state = {
        **Propagator().create_initial_state("SYMBOL", "AS_OF"),
        "investment_plan": "Existing research plan with supplied evidence",
        **{field: f"Supplied {analyst} evidence" for analyst, field in REPORT_KEYS.items()},
    }
    state["analyst_quality"] = {
        analyst: AnalystReportEnvelope(
            analyst=analyst,
            symbol=state["company_of_interest"],
            trade_date=state["trade_date"],
            status=status,
            report_md=state[field],
            findings=findings or [],
            generated_at="GENERATED",
        ).to_dict()
        for analyst, field in REPORT_KEYS.items()
    }
    return state


@pytest.mark.parametrize("status", ["ok", "partial", "missing", "unknown"])
def test_real_producer_envelope_is_consumed_without_rewriting_reports(status):
    """S3-Q-1: current twelve-field envelopes preserve the established contract."""
    state = producer_state(status)
    original = deepcopy(state)
    assert quality_statuses(state) == dict.fromkeys(REPORT_KEYS, status)
    for analyst in REPORT_KEYS:
        assert len(state["analyst_quality"][analyst]) == 12
        view = report_for_stage3(state, analyst)
        assert view.startswith("[UNAVAILABLE ") is (status == "missing")
    assert state == original


@pytest.mark.parametrize("severity,expected", [("warn", "partial"), ("error", "missing")])
def test_real_findings_override_declared_ok_without_mutating_the_envelope(severity, expected):
    """S3-Q-1: finding severity, rather than a made-up error status, governs use."""
    finding = Finding(id="QUALITY-CHECK", severity=severity, message="Quality limit", evidence="SOURCE")
    state = producer_state(findings=[finding])
    original = deepcopy(state)
    assert quality_statuses(state) == dict.fromkeys(REPORT_KEYS, expected)
    assert all(item["status"] == "ok" for item in state["analyst_quality"].values())
    assert state == original


def test_real_parallel_quality_reducer_preserves_each_producer_record():
    """S3-Q-1: consume the existing producer-owned reducer without redeclaration."""
    state = producer_state()
    merged = None
    for analyst, item in state["analyst_quality"].items():
        merged = _merge_analyst_quality(merged, {analyst: item})
    assert merged == state["analyst_quality"]
    state["analyst_quality"] = merged
    assert set(quality_statuses(state).values()) == {"ok"}
    fingerprint = quality_fingerprint(state)
    merged["market"]["provenance"].append({"tool": "ANOTHER-SOURCE"})
    assert quality_fingerprint(state) != fingerprint


def test_actual_analyst_wrapper_maps_social_to_sentiment_and_preserves_report(monkeypatch):
    """S3-Q-1: actual producer output reaches the adapter with the canonical key."""
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    monkeypatch.setattr("tradingagents.guardrails.wrap.consume_prefetch", lambda analyst: [])
    state = producer_state()
    report = "Supplied social report without a tool observation"
    node = guard_analyst(
        analyst="social", report_key="sentiment_report",
        node=lambda value: {"sentiment_report": report},
    )
    update = node(state)
    assert update["sentiment_report"] == report
    assert set(update["analyst_quality"]) == {"sentiment"}
    assert update["analyst_quality"]["sentiment"]["report_md"] == report
    received = {**state, "sentiment_report": report,
                "analyst_quality": _merge_analyst_quality(
                    state["analyst_quality"], update["analyst_quality"])}
    assert quality_statuses(received)["sentiment"] == "unknown"
    assert report in report_for_stage3(received, "sentiment")


def complete_debate():
    state = producer_state()
    guard = Stage3Guard(1)
    plan = "Action: Buy\nReasoning: Available supplied evidence"
    state.update(guard.wrap_trader(lambda value: {
        "trader_investment_plan": plan, "messages": [AIMessage(content=plan)],
    })(state))
    for role in ROLES:
        def speak(value, role=role):
            old = value["risk_debate_state"]
            argument = f"{role} Analyst: Supplied evidence reviewed"
            lower = role.lower()
            return {"risk_debate_state": {
                **old,
                "count": old["count"] + 1,
                "latest_speaker": role,
                "history": old["history"] + "\n" + argument,
                f"{lower}_history": old[f"{lower}_history"] + "\n" + argument,
                f"current_{lower}_response": argument,
            }}
        state.update(guard.wrap_risk(speak, role)(state))
    return state, guard


class LocalModel:
    """A scripted provider with no client, network, retries or external data."""

    def __init__(self, actor, mode="structured", error=None):
        self.actor, self.mode, self.error = actor, mode, error
        self.structured_calls = 0
        self.text_calls = 0

    def result(self):
        if self.actor == "Trader":
            return TraderProposal(action=TraderAction.BUY, reasoning="Supplied evidence reviewed")
        return RiskBallot(action="Buy", reasoning="Supplied evidence reviewed",
                          evidence_fields=["market_report"])

    def with_structured_output(self, schema):
        if self.mode == "unsupported":
            raise NotImplementedError("Structured output is unavailable")

        def invoke(value):
            self.structured_calls += 1
            if self.error is not None:
                raise self.error
            if self.mode == "parse_miss":
                raise OutputParserException("Unusable structured reply")
            return self.result()
        return SimpleNamespace(invoke=invoke)

    def invoke(self, value):
        self.text_calls += 1
        if self.actor == "Trader":
            return AIMessage(content="Action: Buy\nReasoning: Supplied evidence reviewed")
        return AIMessage(content=self.result().model_dump_json())


def invoke_stage3(actor, model):
    if actor == "Trader":
        state = producer_state()
        return Stage3Guard(1).wrap_trader(create_trader(model))(state)
    state, guard = complete_debate()
    return Stage3Voting(guard, model).node("Aggressive")(state)


@pytest.mark.parametrize("actor", ["Trader", "Vote"])
@pytest.mark.parametrize("mode", ["structured", "unsupported", "parse_miss"])
def test_shared_helper_records_each_eligible_stage3_switch_exactly_once(actor, mode):
    """S3-AUDIT-1: existing public helper owns the single switch record."""
    model = LocalModel(actor, mode)
    records = []
    with fallback_recording_scope(records.append):
        update = invoke_stage3(actor, model)
    assert update
    expected = 0 if mode == "structured" else 1
    assert len(records) == expected
    assert model.text_calls == expected
    assert model.structured_calls == (0 if mode == "unsupported" else 1)
    if records:
        assert records[0]["component"] == ("Trader" if actor == "Trader" else "Aggressive Vote")
        assert records[0]["reason_category"] == (
            "structured_unsupported" if mode == "unsupported" else "schema_parse")
        assert records[0]["from_target"] == "structured"
        assert records[0]["to_target"] == "free_text"
        assert records[0]["guarantee_degraded"] is True


@pytest.mark.parametrize("actor", ["Trader", "Vote"])
@pytest.mark.parametrize("error_type", [TimeoutError, RuntimeError, ConnectionError, PermissionError, ValueError])
def test_current_shared_runtime_failures_propagate_without_text_or_fallback(actor, error_type):
    """S3-AUDIT-1: terminal runtime failures are not compatibility recovery."""
    error = error_type("Provider operation did not complete")
    model = LocalModel(actor, error=error)
    records = []
    with fallback_recording_scope(records.append), pytest.raises(error_type) as caught:
        invoke_stage3(actor, model)
    assert caught.value is error
    assert model.structured_calls == 1
    assert model.text_calls == 0
    assert records == []


def test_all_three_ballots_record_three_switches_and_deterministic_steps_record_none():
    """S3-AUDIT-1/S3-V-2: finalization and handoff are not fallback operations."""
    state, guard = complete_debate()
    model = LocalModel("Vote", mode="unsupported")
    voting = Stage3Voting(guard, model)
    records = []
    with fallback_recording_scope(records.append):
        for role in ROLES:
            state.update(voting.node(role)(state))
        assert len(records) == 3
        state.update(voting.finalize(state))
        state.update(voting.handoff(state))
    assert [record["component"] for record in records] == [f"{role} Vote" for role in ROLES]
    assert state["stage3_control"]["status"] == "READY"
    assert state["stage3_vote"]["status"] == "FINALIZED"
    assert model.text_calls == 3


def test_actual_research_manager_plan_is_accepted_without_forcing_trader_hold():
    """S3-H-1: current S2 procedural Hold is valid prose, not a forced S3 action."""
    state = producer_state()
    calls = []

    class InvalidResearchModel:
        def with_structured_output(self, schema):
            def invoke(value):
                calls.append(value)
                return ResearchPlan(recommendation="Buy", rationale="", strategic_actions="")
            return SimpleNamespace(invoke=invoke)

    records = []
    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        update = create_research_manager(InvalidResearchModel())(state)
    assert len(calls) == 2
    assert records == []
    assert set(update) == {"investment_plan", "investment_debate_state"}
    assert update["investment_plan"].startswith("**Recommendation**: Hold")
    assert "could not be validated" in update["investment_plan"]
    state.update(update)
    original_plan = state["investment_plan"]
    trader_update = Stage3Guard(1).wrap_trader(create_trader(LocalModel("Trader")))(state)
    assert trader_update["stage3_control"]["trader_action"] == "Buy"
    assert state["investment_plan"] == original_plan
