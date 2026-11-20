"""Cross-layer regressions for report availability and explicit Trader actions."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from tradingagents.agents.research_support.quality import (
    evaluate_analyst_quality,
    evaluate_analyst_report,
    render_report_material,
)
from tradingagents.agents.risk_mgmt.aggressive_debator import create_aggressive_debator
from tradingagents.agents.risk_mgmt.conservative_debator import create_conservative_debator
from tradingagents.agents.risk_mgmt.neutral_debator import create_neutral_debator
from tradingagents.agents.schemas import TraderAction, TraderProposal, render_trader_proposal
from tradingagents.agents.stage3_guard import Stage3ContractError, Stage3Guard, parse_trader_action
from tradingagents.agents.stage3_portfolio import read_stage3_portfolio_handoff
from tradingagents.agents.stage3_quality import (
    REPORT_KEYS,
    quality_statuses,
    render_stage3_quality_summary,
    report_for_stage3,
)
from tradingagents.agents.trader.trader import create_trader
from tradingagents.graph.propagation import Propagator
from tradingagents.guardrails.envelope import AnalystReportEnvelope, Finding
from tradingagents.guardrails.wrap import guard_analyst


def available_state():
    state = Propagator().create_initial_state("SYMBOL", "AS_OF")
    state["investment_plan"] = "Research basis from the supplied reports"
    state["analyst_quality"] = {}
    for analyst, field in REPORT_KEYS.items():
        state[field] = f"Available {analyst} evidence"
        state["analyst_quality"][analyst] = envelope(state, analyst)
    return state


def envelope(state, analyst, *, findings=None, status="ok"):
    return AnalystReportEnvelope(
        analyst=analyst,
        symbol=state["company_of_interest"],
        trade_date=state["trade_date"],
        status=status,
        report_md=state[REPORT_KEYS[analyst]],
        findings=findings or [],
        generated_at="GENERATED",
    ).to_dict()


class LocalModel:
    def __init__(self):
        self.contexts = []

    def with_structured_output(self, schema):
        def invoke(value):
            self.contexts.append(str(value))
            return TraderProposal(action=TraderAction.HOLD, reasoning="Available reports reviewed")
        return SimpleNamespace(invoke=invoke)

    def invoke(self, value):
        self.contexts.append(str(value))
        return SimpleNamespace(content="Available reports and the candidate were reviewed")


def complete_handoff(state):
    state = deepcopy(state)
    model = LocalModel()
    guard = Stage3Guard(1)
    state.update(guard.wrap_trader(create_trader(model))(state))
    for role, factory in (
        ("Aggressive", create_aggressive_debator),
        ("Conservative", create_conservative_debator),
        ("Neutral", create_neutral_debator),
    ):
        state.update(guard.wrap_risk(factory(model), role)(state))
    state.update(guard.handoff(state))
    receipt = read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=False)
    return state, receipt, model


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_empty_report_is_unavailable_even_when_the_producer_declares_ok(text):
    state = available_state()
    state["news_report"] = text
    state["analyst_quality"]["news"] = envelope(state, "news")
    original = deepcopy(state)

    decision = evaluate_analyst_report(state["analyst_quality"]["news"], text, "news")
    assert decision["decision"] == "excluded"
    assert quality_statuses(state)["news"] == "missing"
    assert report_for_stage3(state, "news") == ""
    completed, receipt, _ = complete_handoff(state)
    assert receipt["requires_portfolio_review"] is True
    assert receipt["review_reasons"] == ["evidence_quality"]
    assert completed["analyst_quality"] == original["analyst_quality"]
    assert state == original


@pytest.mark.parametrize("status", ["ok", "partial", "unknown"])
def test_unfinished_checks_cannot_be_promoted_to_healthy_evidence(status):
    state = available_state()
    state["news_report"] = "UNVERIFIED_NEWS_BODY"
    state["analyst_quality"]["news"] = envelope(
        state,
        "news",
        status=status,
        findings=[Finding(id="CHECK-ERROR", severity="info",
                          message="A checker did not finish", evidence="CHECKER")],
    )
    original = deepcopy(state)
    reports = {field: state[field] for field in REPORT_KEYS.values()}
    stage2 = evaluate_analyst_quality(state["analyst_quality"], reports)
    news = next(item for item in stage2 if item["analyst"] == "news")
    assert news["decision"] == "unverified"
    assert "UNVERIFIED_NEWS_BODY" not in render_report_material(stage2)["news"]
    assert quality_statuses(state)["news"] == "unknown"
    assert "UNVERIFIED_NEWS_BODY" not in report_for_stage3(state, "news")
    assert "checks did not complete" in render_stage3_quality_summary(state)

    completed, receipt, model = complete_handoff(state)
    assert receipt["requires_portfolio_review"] is True
    assert receipt["quality_status"]["news"] == "unknown"
    assert all("UNVERIFIED_NEWS_BODY" not in context for context in model.contexts)
    assert completed["analyst_quality"] == original["analyst_quality"]
    assert state == original


def test_actual_s1_checker_crash_remains_fail_open_but_consumers_require_review(monkeypatch):
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "false")
    monkeypatch.setattr("tradingagents.guardrails.wrap.consume_prefetch", lambda analyst: [])

    def failed_check(*args):
        raise RuntimeError("Checker unavailable")

    monkeypatch.setattr("tradingagents.guardrails.wrap.run_checks", failed_check)
    state = available_state()
    state["messages"] = [
        AIMessage(content="", tool_calls=[{"id": "source", "name": "get_news", "args": {}}]),
        ToolMessage(content="Available source material", tool_call_id="source", name="get_news"),
    ]
    report = "Unchanged news report"
    update = guard_analyst(
        analyst="news", report_key="news_report",
        node=lambda value: {"news_report": report, "messages": []},
    )(state)
    produced = update["analyst_quality"]["news"]
    assert update["news_report"] == report
    assert produced["status"] == "ok"
    assert [(f["id"], f["severity"]) for f in produced["findings"]] == [("CHECK-ERROR", "info")]

    state["news_report"] = report
    state["analyst_quality"]["news"] = produced
    assert evaluate_analyst_report(produced, report, "news")["decision"] == "unverified"
    assert quality_statuses(state)["news"] == "unknown"
    _, receipt, _ = complete_handoff(state)
    assert receipt["requires_portfolio_review"] is True


def test_readable_error_still_takes_precedence_over_incomplete_checks():
    state = available_state()
    state["analyst_quality"]["news"] = envelope(
        state, "news", findings=[
            Finding(id="CHECK-ERROR", severity="info", message="Checks skipped", evidence="CHECKER"),
            Finding(id="D-4", severity="error", message="Report error", evidence="SOURCE"),
        ],
    )
    assert quality_statuses(state)["news"] == "missing"
    item = state["analyst_quality"]["news"]
    assert evaluate_analyst_report(item, state["news_report"], "news")["decision"] == "excluded"


def test_ordinary_info_does_not_downgrade_completed_healthy_checks():
    state = available_state()
    state["analyst_quality"]["news"] = envelope(
        state, "news", findings=[
            Finding(id="SOURCE-NOTE", severity="info", message="Source note", evidence="SOURCE"),
        ],
    )
    item = state["analyst_quality"]["news"]
    assert evaluate_analyst_report(item, state["news_report"], "news")["decision"] == "evidence"
    assert quality_statuses(state)["news"] == "ok"
    _, receipt, _ = complete_handoff(state)
    assert receipt["requires_portfolio_review"] is False


@pytest.mark.parametrize("quality_mode", ["absent", "null", "empty"])
def test_nonempty_reports_without_quality_stay_unknown_and_require_review(quality_mode):
    state = available_state()
    if quality_mode == "absent":
        state.pop("analyst_quality")
    else:
        state["analyst_quality"] = None if quality_mode == "null" else {}
    original = deepcopy(state)
    assert quality_statuses(state) == dict.fromkeys(REPORT_KEYS, "unknown")
    for analyst, field in REPORT_KEYS.items():
        assert report_for_stage3(state, analyst) == state[field]
        assert evaluate_analyst_report(None, state[field], analyst)["decision"] == "unverified"
    _, receipt, _ = complete_handoff(state)
    assert receipt["quality_status"] == dict.fromkeys(REPORT_KEYS, "unknown")
    assert receipt["requires_portfolio_review"] is True
    assert receipt["review_reasons"] == ["evidence_quality"]
    assert state == original


@pytest.mark.parametrize("text,action", [
    ("Buy", "Buy"),
    ("**Sell**\nReasoning: Available evidence", "Sell"),
    ("**Action**: Buy", "Buy"),
    ("**Action:** Buy", "Buy"),
    ("**Action:** **Hold**", "Hold"),
    ("**Action: Sell**", "Sell"),
    ("FINAL TRANSACTION PROPOSAL: **BUY**", "Buy"),
    ("**Action:** Buy\nFINAL TRANSACTION PROPOSAL: **BUY**", "Buy"),
])
def test_explicit_supported_action_formats_remain_compatible(text, action):
    assert parse_trader_action(text) == action


@pytest.mark.parametrize("text", [
    "Action: Buy\nAction: Liquidate",
    "Action: Buy\nAction:",
    "Buy\nFINAL TRANSACTION PROPOSAL: Overweight",
    "**Action:** Buy\n**Action:** Sell",
    "Action: Buy\nFINAL TRANSACTION PROPOSAL: Liquidate",
    "FINAL TRANSACTION PROPOSAL: **BUY**\nAction: Sell or Hold",
])
def test_every_explicit_action_line_must_be_supported_and_consistent(text):
    with pytest.raises(Stage3ContractError) as caught:
        parse_trader_action(text)
    assert caught.value.code == "TRADER_ACTION_INVALID"


@pytest.mark.parametrize("action", list(TraderAction))
def test_current_structured_renderer_still_round_trips(action):
    plan = render_trader_proposal(TraderProposal(action=action, reasoning="Available reports reviewed"))
    assert parse_trader_action(plan) == action.value


def test_action_words_in_reasoning_are_not_reinterpreted_as_an_action():
    assert parse_trader_action("Action: Hold\nReasoning: Buy and Sell cases remain balanced") == "Hold"
    with pytest.raises(Stage3ContractError):
        parse_trader_action("Reasoning: Buy and Sell cases remain balanced")
