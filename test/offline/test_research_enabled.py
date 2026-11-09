"""Opt-in Research Manager path (``research_enabled``).

The flag defaults to false, so a run that never sets it keeps the existing
structured-or-free-text behavior. When enabled, the node requires the model's
native structured reply, validates it against ``ResearchPlan`` (one of the five
ratings, non-blank rationale and strategic actions) and renders it with
``render_research_plan``; a content failure raises instead of issuing another
request, switching to free text, or substituting a rating. Runtime errors such
as timeouts propagate unchanged.

The node is exercised directly with a fake model and a fixed offline fixture of
four analyst reports plus debate history.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from tradingagents.agents.managers.research_manager import (
    ResearchPlanValidationError,
    create_research_manager,
)
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan
from tradingagents.dataflows.config import run_config

ANALYST_REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. Momentum is "
        "constructive but not overbought."
    ),
    "sentiment_report": (
        "**Overall Sentiment:** **Mildly Bullish** (Score: 6.2/10). Reporting is "
        "positive on data-center demand; retail chatter is mixed."
    ),
    "news_report": (
        "Headlines focus on a new accelerator launch and steady cloud capex; one "
        "analyst flags valuation risk."
    ),
    "fundamentals_report": (
        "Revenue grew 32% year over year with a 74% gross margin; forward P/E is "
        "elevated relative to peers."
    ),
}

DEBATE_HISTORY = (
    "Bull Researcher: Accelerator demand and margin expansion support a premium "
    "multiple.\n"
    "Bear Researcher: The valuation already prices in years of growth; a capex "
    "pause would pressure estimates."
)


def _state() -> dict:
    return {
        "company_of_interest": "NVDA",
        **ANALYST_REPORTS,
        "investment_debate_state": {
            "history": DEBATE_HISTORY,
            "bull_history": "Bull Researcher: Accelerator demand.",
            "bear_history": "Bear Researcher: Valuation risk.",
            "current_response": "",
            "count": 1,
        },
    }


def _cacheable_plan() -> ResearchPlan:
    return ResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="Bull case is stronger: demand and margin expansion dominate.",
        strategic_actions="Scale in over two weeks to a standard allocation; reassess on capex news.",
    )


def _fake_model(reply=None, side_effect=None) -> MagicMock:
    """A model whose native structured call returns ``reply`` or raises ``side_effect``."""
    structured = MagicMock()
    if side_effect is not None:
        structured.invoke.side_effect = side_effect
    else:
        structured.invoke.return_value = reply
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    return llm


@pytest.mark.unit
def test_flag_off_keeps_the_existing_behavior():
    """With no research_enabled in the run config, the node falls back as before."""
    plain = "**Recommendation**: Hold\n\n**Rationale**: x\n\n**Strategic Actions**: y"
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = MagicMock(content=plain)

    result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == plain


@pytest.mark.unit
def test_valid_plan_renders_in_one_call():
    """A valid native structured reply is rendered and returned in a single call."""
    llm = _fake_model(reply=_cacheable_plan())

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == (
        "**Recommendation**: Overweight\n"
        "\n"
        "**Rationale**: Bull case is stronger: demand and margin expansion dominate.\n"
        "\n"
        "**Strategic Actions**: Scale in over two weeks to a standard allocation; "
        "reassess on capex news."
    )
    # Preserves the node's return keys and the debate round count.
    assert result["investment_debate_state"]["count"] == 1
    assert result["investment_debate_state"]["current_response"] == result["investment_plan"]
    llm.with_structured_output.return_value.invoke.assert_called_once()
    llm.invoke.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize("field", ["rationale", "strategic_actions"])
def test_blank_structured_field_is_rejected_at_the_boundary(field):
    """A blank rationale or strategic actions raises rather than retrying or falling back."""
    plan = _cacheable_plan().model_copy(update={field: "   "})
    llm = _fake_model(reply=plan)

    with run_config({"research_enabled": True}), \
            pytest.raises(ResearchPlanValidationError, match=field.replace("_", " ")):
        create_research_manager(llm)(_state())

    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_rating_outside_the_five_tiers_is_rejected_at_the_boundary():
    """An invalid rating never parses; the boundary surfaces it instead of defaulting to Hold."""
    unknown = MagicMock()

    def raise_validation_error(_prompt):
        try:
            ResearchPlan(recommendation="Strong Buy", rationale="r", strategic_actions="a")
        except ValidationError as exc:
            raise exc

    unknown.invoke.side_effect = raise_validation_error
    llm = MagicMock()
    llm.with_structured_output.return_value = unknown

    with run_config({"research_enabled": True}), pytest.raises(ValidationError):
        create_research_manager(llm)(_state())

    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_timeout_propagates_unchanged():
    """A provider timeout on the enabled path surfaces unchanged; no fallback fires."""
    timeout = TimeoutError("request timed out")
    llm = _fake_model(side_effect=timeout)

    with run_config({"research_enabled": True}), pytest.raises(TimeoutError) as caught:
        create_research_manager(llm)(_state())

    assert caught.value is timeout
    llm.invoke.assert_not_called()
