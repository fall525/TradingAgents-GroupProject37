"""Cross-stage acceptance tests for the completed Stage 2 Manager path.

These tests use the real entry points, not internals:

- the real enhanced Research Manager node (``create_research_manager``) over an
  active Stage 2 research brief, and
- the real Stage 3 entry ``Stage3Guard(1).wrap_trader(create_trader(...))``,
  which validates a nonblank ``investment_plan`` and records it as the trader
  proposal.

They verify the Manager's exact three-section ``investment_plan`` (normal and
programmatic Hold) reaches Stage 3 unchanged; Stage 1 ``analyst_quality`` stays
read-only; content repair/Hold record no fallback; a genuine structured-to-text
switch is recorded once; provider/runtime failures propagate unchanged; and
``research_enabled=False`` preserves legacy behaviour.

No production code is changed by this file.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage
from test_research_manager_disposition import (
    _good_dispositions,
    _json_plan,
    _manager_state,
    _market_id,
    _requirements_state,
    _valid_plan,
)

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.research_support.manager_plan import (
    EnhancedResearchPlan,
    to_research_plan,
)
from tradingagents.agents.schemas import PortfolioRating, TraderAction, TraderProposal
from tradingagents.agents.stage3_guard import Stage3Guard
from tradingagents.agents.trader.trader import create_trader
from tradingagents.dataflows.config import run_config
from tradingagents.graph.propagation import Propagator
from tradingagents.reliability import fallback_recording_scope

_PLAN_HEADINGS = (
    "**Recommendation**:",
    "**Rationale**:",
    "**Strategic Actions**:",
)


# --- Real Stage 3 entry point around the real Trader node -----------------


def _trader_model(captured):
    """A Trader model that records the prompt it receives and returns a valid proposal.

    The Trader is a read-only dependency here; the assertion is on the plan it
    receives through the Stage 3 entry point.
    """
    proposal = TraderProposal(
        action=TraderAction.BUY,
        reasoning="Plan reviewed.",
    )
    structured = SimpleNamespace(invoke=lambda prompt: (
        captured.append(prompt), proposal
    )[1])
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = AIMessage(content="unused")
    return llm


def _stage3_state(manager_state, plan):
    """A real Stage 3 producer state carrying the Manager's plan + Stage 1 quality.

    Built from the graph's own initial state so the Stage 3 input contract (all
    four report fields, fresh risk state) is honoured. ``investment_plan`` is the
    Manager's rendered string under test.
    """
    state = Propagator().create_initial_state("NVDA", "2026-01-09")
    state["investment_plan"] = plan
    for key in ("market_report", "sentiment_report", "news_report", "fundamentals_report"):
        state[key] = manager_state.get(key, "")
    state["analyst_quality"] = manager_state.get("analyst_quality")
    return state


def _run_stage3_trader(manager_state, plan):
    """Send ``plan`` through the real Stage 3 entry point; return (trader_prompts, update)."""
    captured = []
    llm = _trader_model(captured)
    state = _stage3_state(manager_state, plan)
    update = Stage3Guard(1).wrap_trader(create_trader(llm))(state)
    return captured, update, state


def _trader_user_text(prompt_messages):
    """The user message content the Trader received (list of role/content dicts)."""
    return " ".join(m["content"] for m in prompt_messages if m["role"] == "user")


def _run_manager(returns, *, records_out=None, llm=None, state=None):
    """Run the real enhanced Manager node and return its output dict."""
    state = state if state is not None else _manager_state()
    if llm is None:
        structured = MagicMock()
        structured.invoke.side_effect = list(returns)
        llm = MagicMock()
        llm.with_structured_output.return_value = structured
        llm.invoke.return_value = AIMessage(content="unused")
    if records_out is None:
        with run_config({"research_enabled": True}):
            return create_research_manager(llm)(state)
    with run_config({"research_enabled": True}), fallback_recording_scope(records_out.append):
        return create_research_manager(llm)(state)


# --- 1. Normal Manager result reaches Stage 3 exactly ----------------------


@pytest.mark.unit
def test_normal_manager_plan_reaches_stage3_as_exact_three_section_plan():
    manager_out = _run_manager([_valid_plan()])
    plan = manager_out["investment_plan"]

    # Nonblank and exactly the three expected sections in order.
    assert plan.strip()
    positions = [plan.index(h) for h in _PLAN_HEADINGS]
    assert positions == sorted(positions)
    assert plan.count("**Recommendation**:") == 1
    assert plan.count("**Rationale**:") == 1
    assert plan.count("**Strategic Actions**:") == 1

    # The real Stage 3 entry accepts it unchanged and the Trader receives it verbatim.
    captured, update, state = _run_stage3_trader(_manager_state(), plan)
    user_text = _trader_user_text(captured[0])
    assert f"Proposed Investment Plan:\n{plan}" in user_text
    # The Stage 3 control recorded the plan fingerprint (accepted, not rejected).
    assert update["stage3_control"]["proposal_fingerprint"]
    # Stage 3 kept the plan as the trader proposal (Trader proposed its own text,
    # but the Manager's plan was what it was given).
    assert state["investment_plan"] == plan


# --- 2. Programmatic Hold reaches Stage 3 unchanged ------------------------


@pytest.mark.unit
def test_programmatic_hold_reaches_stage3_unchanged():
    # Two invalid content replies (missing dispositions) exhaust the budget.
    bad = EnhancedResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="r",
        strategic_actions="a",
        action_direction="increase",
        dispositions=[_good_dispositions()[0]],
    )
    manager_out = _run_manager([bad, bad])
    plan = manager_out["investment_plan"]
    assert "**Recommendation**: Hold" in plan
    assert "could not be validated" in plan

    captured, update, _state = _run_stage3_trader(_manager_state(), plan)
    user_text = _trader_user_text(captured[0])
    assert f"Proposed Investment Plan:\n{plan}" in user_text
    assert update["stage3_control"]["proposal_fingerprint"]


# --- 3. Stage 1 analyst_quality stays read-only ---------------------------


@pytest.mark.unit
def test_stage1_analyst_quality_remains_read_only_through_manager_and_stage3():
    state = _manager_state()
    before = copy.deepcopy(state["analyst_quality"])

    manager_out = _run_manager([_valid_plan()], state=state)
    assert state["analyst_quality"] == before

    _captured, _update, stage3_state = _run_stage3_trader(state, manager_out["investment_plan"])
    # The Stage 3 view did not mutate the envelope either.
    assert stage3_state["analyst_quality"] == before


# --- 4. Content repair and Hold create no fallback events -----------------


@pytest.mark.unit
def test_content_repair_records_no_fallback():
    state = _manager_state()
    bad = EnhancedResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="   ",  # blank -> content failure -> repair
        strategic_actions="a",
        action_direction="increase",
        evidence_references=[_market_id(_requirements_state())],
        dispositions=_good_dispositions(),
    )
    records = []
    manager_out = _run_manager([bad, _valid_plan()], records_out=records, state=state)
    assert records == [], f"content repair must not record fallback: {records}"
    assert manager_out["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_programmatic_hold_records_no_fallback():
    state = _manager_state()
    bad = EnhancedResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="r",
        strategic_actions="a",
        action_direction=None,  # invalid -> both calls fail -> programmatic Hold
    )
    records = []
    manager_out = _run_manager([bad, bad], records_out=records, state=state)
    assert records == [], f"programmatic Hold must not record fallback: {records}"
    assert "**Recommendation**: Hold" in manager_out["investment_plan"]


# --- 5. A real structured-to-text switch is recorded once -----------------


@pytest.mark.unit
def test_real_structured_to_text_switch_records_once():
    # A schema-parse miss (structured returns None) switches once to JSON text.
    state = _manager_state()
    structured = MagicMock()
    structured.invoke.return_value = None  # invoke_structured -> schema-parse miss
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = AIMessage(content=_json_plan())

    records = []
    manager_out = _run_manager([], records_out=records, llm=llm, state=state)
    assert len(records) == 1, f"exactly one switch expected, got {records}"
    assert records[0]["reason_category"] == "schema_parse"
    assert manager_out["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_structured_unsupported_switch_records_once():
    state = _manager_state()
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = AIMessage(content=_json_plan())
    records = []
    manager_out = _run_manager([], records_out=records, llm=llm, state=state)
    assert len(records) == 1
    assert records[0]["reason_category"] == "structured_unsupported"
    assert manager_out["investment_plan"].startswith("**Recommendation**: Overweight")


# --- 6. Provider/runtime failures propagate -------------------------------


def _http_error(cls, status):
    response = httpx.Response(status, request=httpx.Request("GET", "https://example.invalid"))
    return cls("raw provider error", response=response, body={"key": "x"})


_RUNTIME_ERRORS = [
    pytest.param(lambda: TimeoutError("timed out"), id="timeout"),
    pytest.param(
        lambda: openai.APITimeoutError(request=httpx.Request("GET", "https://example.invalid")),
        id="api-timeout",
    ),
    pytest.param(lambda: _http_error(openai.AuthenticationError, 401), id="authentication"),
    pytest.param(lambda: _http_error(openai.RateLimitError, 429), id="rate-limit"),
    pytest.param(lambda: ConnectionError("network down"), id="network-connection"),
    pytest.param(lambda: httpx.ConnectError("network"), id="network-httpx"),
    pytest.param(
        lambda: openai.APIConnectionError(
            request=httpx.Request("GET", "https://example.invalid")
        ),
        id="api-connection",
    ),
    pytest.param(lambda: _http_error(openai.InternalServerError, 500), id="internal-server-5xx"),
    pytest.param(lambda: RuntimeError("unknown provider failure"), id="unknown-runtime"),
]


@pytest.mark.unit
@pytest.mark.parametrize("make_error", _RUNTIME_ERRORS)
def test_runtime_failure_propagates_unchanged(make_error):
    state = _manager_state()
    error = make_error()
    structured = MagicMock()
    structured.invoke.side_effect = error
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    with run_config({"research_enabled": True}), pytest.raises(type(error)) as caught:
        create_research_manager(llm)(state)
    # Same exception instance propagates; it never becomes a Hold or free text.
    assert caught.value is error
    assert llm.invoke.call_count == 0


# --- 7. research_enabled=False preserves legacy behaviour -----------------


@pytest.mark.unit
def test_disabled_path_uses_legacy_structured_reply():
    plan = to_research_plan(_valid_plan())
    state = _manager_state()
    structured = MagicMock()
    structured.invoke.return_value = plan
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    with run_config({"research_enabled": False}):
        out = create_research_manager(llm)(state)
    assert out["investment_plan"] == (
        f"**Recommendation**: {plan.recommendation.value}\n\n"
        f"**Rationale**: {plan.rationale}\n\n"
        f"**Strategic Actions**: {plan.strategic_actions}"
    )
    # No JSON enhanced instructions appended on the disabled structured path.
    prompt = structured.invoke.call_args.args[0]
    assert '"dispositions"' not in prompt


@pytest.mark.unit
def test_disabled_path_uses_legacy_free_text_reply():
    text = (
        "**Recommendation**: Hold\n\n"
        "**Rationale**: Balanced.\n\n"
        "**Strategic Actions**: Maintain the position."
    )
    state = _manager_state()
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = AIMessage(content=text)
    with run_config({"research_enabled": False}):
        out = create_research_manager(llm)(state)
    assert out["investment_plan"] == text
    # The disabled free-text path does not append the enhanced JSON contract.
    prompt = llm.invoke.call_args.args[0]
    assert '"dispositions"' not in prompt
