"""Stage 2 Manager rating and strategic-action consistency.

The enhanced Manager plan must carry an ``action_direction`` consistent with its
recommendation:

- Buy / Overweight  -> increase
- Hold              -> maintain
- Underweight       -> reduce
- Sell              -> exit_or_avoid

A normal model-generated Hold that supplies ``maintain`` is valid and keeps its
own rationale; it is distinct from the programmatic Hold produced only after the
content-repair budget is spent. Invalid content uses the existing one-repair
budget; runtime failures still propagate unchanged. The public three-section
``investment_plan`` renderer is unchanged and the direction never leaks into it.
Stage 3 production code and state channels are untouched.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from test_research_manager_disposition import (
    _good_dispositions,
    _json_plan,
    _manager_state,
    _market_id,
    _requirements_state,
    _structured_llm,
)

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.research_support.manager_plan import EnhancedResearchPlan
from tradingagents.agents.research_support.manager_validation import (
    ACTION_DIRECTION_BY_RATING,
    manager_requirements,
    validate_manager_plan,
)
from tradingagents.agents.schemas import PortfolioRating
from tradingagents.dataflows.config import run_config

_EXPECTED = {
    PortfolioRating.BUY: "increase",
    PortfolioRating.OVERWEIGHT: "increase",
    PortfolioRating.HOLD: "maintain",
    PortfolioRating.UNDERWEIGHT: "reduce",
    PortfolioRating.SELL: "exit_or_avoid",
}


def _plan(recommendation, action_direction, **kwargs):
    return EnhancedResearchPlan(
        recommendation=recommendation,
        rationale="Rationale text.",
        strategic_actions="Actions text.",
        action_direction=action_direction,
        evidence_references=kwargs.get("evidence_references", []),
        dispositions=kwargs.get("dispositions", _good_dispositions()),
    )


# --- Mapping table ---------------------------------------------------------


@pytest.mark.unit
def test_mapping_table_is_exact():
    assert ACTION_DIRECTION_BY_RATING == _EXPECTED


@pytest.mark.unit
@pytest.mark.parametrize("rating,direction", list(_EXPECTED.items()))
def test_consistent_direction_is_accepted(rating, direction):
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(rating, direction, evidence_references=[_market_id(state)])
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
@pytest.mark.parametrize("rating,direction", list(_EXPECTED.items()))
def test_wrong_direction_is_rejected(rating, direction):
    state = _requirements_state()
    req = manager_requirements(state)
    others = [d for d in set(_EXPECTED.values()) if d != direction]
    for wrong in others:
        plan = _plan(rating, wrong, evidence_references=[_market_id(state)])
        problems = validate_manager_plan(plan, req)
        assert any("direction" in p.lower() for p in problems), (rating, wrong)


@pytest.mark.unit
def test_missing_direction_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = EnhancedResearchPlan(
        recommendation=PortfolioRating.BUY,
        rationale="r",
        strategic_actions="a",
        action_direction=None,
        evidence_references=[_market_id(state)],
        dispositions=_good_dispositions(),
    )
    problems = validate_manager_plan(plan, req)
    assert any("direction" in p.lower() for p in problems)


@pytest.mark.unit
def test_direction_validation_inactive_without_requirements():
    req = manager_requirements(None)
    plan = EnhancedResearchPlan(
        recommendation=PortfolioRating.BUY,
        rationale="r",
        strategic_actions="a",
        action_direction=None,
    )
    assert validate_manager_plan(plan, req) == []


# --- Node integration: Hold distinction, repair budget, runtime -----------


def _structured(llm_calls):
    return _structured_llm(llm_calls)


@pytest.mark.unit
def test_model_hold_with_maintain_is_accepted_and_keeps_its_rationale():
    """A model Hold supplies ``maintain`` and is not the programmatic Hold."""
    state = _manager_state()
    hold = _plan(
        PortfolioRating.HOLD, "maintain",
        evidence_references=[],
    )
    hold = hold.model_copy(update={"rationale": "Balanced after weighing both sides."})
    llm, structured = _structured_llm([hold])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    assert structured.invoke.call_count == 1
    ip = result["investment_plan"]
    assert "**Recommendation**: Hold" in ip
    assert "Balanced after weighing both sides." in ip
    assert "could not be validated" not in ip


@pytest.mark.unit
def test_wrong_direction_then_repair_is_accepted():
    state = _manager_state()
    bad = _plan(PortfolioRating.OVERWEIGHT, "reduce",
                evidence_references=[_market_id(state)])
    good = _plan(PortfolioRating.OVERWEIGHT, "increase",
                 evidence_references=[_market_id(state)])
    llm, structured = _structured_llm([bad, good])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    assert structured.invoke.call_count == 2
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_two_wrong_directions_yield_programmatic_hold():
    state = _manager_state()
    bad = _plan(PortfolioRating.OVERWEIGHT, "reduce",
                evidence_references=[_market_id(state)])
    llm, structured = _structured_llm([bad, bad])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    assert structured.invoke.call_count == 2
    ip = result["investment_plan"]
    assert "**Recommendation**: Hold" in ip
    # Distinct programmatic Hold marker.
    assert "could not be validated" in ip


@pytest.mark.unit
def test_runtime_failure_propagates_not_hold():
    state = _manager_state()
    boom = TimeoutError("provider timed out")
    llm, structured = _structured_llm(None, side_effect=boom)
    with run_config({"research_enabled": True}), pytest.raises(TimeoutError):
        create_research_manager(llm)(state)
    assert structured.invoke.call_count == 1


@pytest.mark.unit
def test_text_fallback_carries_and_validates_direction():
    state = _manager_state()
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = MagicMock(content=_json_plan(recommendation="Overweight"))
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    ip = result["investment_plan"]
    assert ip.startswith("**Recommendation**: Overweight")
    # The JSON contract in the text prompt names the action_direction field.
    prompt = llm.invoke.call_args_list[0].args[0]
    assert "action_direction" in prompt


@pytest.mark.unit
def test_text_fallback_wrong_direction_then_hold():
    state = _manager_state()
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    bad = _json_plan(recommendation="Overweight").replace('"increase"', '"reduce"')
    llm.invoke.side_effect = [MagicMock(content=bad), MagicMock(content=bad)]
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    ip = result["investment_plan"]
    assert "**Recommendation**: Hold" in ip
    assert "could not be validated" in ip


@pytest.mark.unit
def test_direction_never_leaks_into_public_plan():
    state = _manager_state()
    plan = _plan(PortfolioRating.OVERWEIGHT, "increase",
                 evidence_references=[_market_id(state)])
    llm, _structured = _structured_llm([plan])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(state)
    ip = result["investment_plan"]
    assert "increase" not in ip.lower()
    assert "action_direction" not in ip
    # Three-section format preserved.
    assert "**Recommendation**:" in ip
    assert "**Rationale**:" in ip
    assert "**Strategic Actions**:" in ip
