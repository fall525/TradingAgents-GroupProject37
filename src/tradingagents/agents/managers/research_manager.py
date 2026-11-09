"""Research Manager: turns the bull/bear debate into a structured investment plan for the trader."""

from __future__ import annotations

from tradingagents.agents.context import get_instrument_context_from_state, get_language_instruction
from tradingagents.agents.schemas import ResearchPlan, render_research_plan
from tradingagents.agents.structured import (
    NO_EXTERNAL_TOOLS,
    bind_structured,
    invoke_structured_or_freetext,
)
from tradingagents.dataflows.config import get_config


# Content-validation failure for the opt-in (``research_enabled``) path. Raised
# when the model's native structured reply does not carry a usable plan; the
# node surfaces it instead of issuing another request, switching to free text,
# or substituting a rating.
class ResearchPlanValidationError(ValueError):
    """The Research Manager's structured reply failed content validation."""


def _validate_research_plan(plan: ResearchPlan) -> None:
    """Require a non-blank rationale and strategic actions on a parsed plan.

    The rating is enforced by the schema's enum during parsing; this checks the
    free-text fields, which the schema accepts as empty strings.
    """
    if not (plan.rationale or "").strip():
        raise ResearchPlanValidationError("Research Manager rationale is blank")
    if not (plan.strategic_actions or "").strip():
        raise ResearchPlanValidationError("Research Manager strategic actions are blank")


def create_research_manager(llm):
    structured_llm = bind_structured(llm, ResearchPlan, "Research Manager")

    def research_manager_node(state) -> dict:
        instrument_context = get_instrument_context_from_state(state)
        history = state["investment_debate_state"].get("history", "")

        investment_debate_state = state["investment_debate_state"]

        prompt = f"""As the Research Manager and debate facilitator, your role is to critically evaluate this round of debate and deliver a clear, actionable investment plan for the trader.

{instrument_context}

---

**Rating Scale** (use exactly one):
- **Buy**: Strong conviction in the bull thesis; recommend taking or growing the position
- **Overweight**: Constructive view; recommend gradually increasing exposure
- **Hold**: Balanced view; recommend maintaining the current position
- **Underweight**: Cautious view; recommend trimming exposure
- **Sell**: Strong conviction in the bear thesis; recommend exiting or avoiding the position

The debate always contains conflicting arguments; deciding which side is stronger is the job, so conflict alone is not a reason to Hold. Commit to the side with the stronger case, sized by how decisively it wins. Choose Hold only when the evidence is still balanced after that weighing, or too thin to support a call; do not manufacture a direction to appear decisive. Weigh the bull and bear cases on their merits, independent of which side spoke first or last.

---

**Debate History:**
{history}

## Output

Write these sections, in this order, starting with the recommendation on its own line:

- **Recommendation**: exactly one of Buy / Overweight / Hold / Underweight / Sell
- **Rationale**: which arguments decided it
- **Strategic Actions**: concrete steps for the trader, sized against a standard allocation

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()

        if get_config().get("research_enabled", False):
            # Opt-in path: require a native structured reply and validate its
            # content at this boundary. There is deliberately no second request,
            # no free-text fallback and no substituted rating here; a provider
            # timeout or other runtime error propagates unchanged.
            if structured_llm is None:
                raise ResearchPlanValidationError(
                    "Research Manager requires native structured output, which this provider does not support"
                )
            plan = structured_llm.invoke(prompt)
            _validate_research_plan(plan)
            investment_plan = render_research_plan(plan)
        else:
            investment_plan = invoke_structured_or_freetext(
                structured_llm,
                llm,
                prompt,
                render_research_plan,
                "Research Manager",
            )

        new_investment_debate_state = {
            "history": investment_debate_state.get("history", ""),
            "bear_history": investment_debate_state.get("bear_history", ""),
            "bull_history": investment_debate_state.get("bull_history", ""),
            "current_response": investment_plan,
            "count": investment_debate_state["count"],
        }

        return {
            "investment_debate_state": new_investment_debate_state,
            "investment_plan": investment_plan,
        }

    return research_manager_node
