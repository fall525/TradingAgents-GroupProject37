"""Research Manager: turns the bull/bear debate into a structured investment plan for the trader."""

from __future__ import annotations

import re

from pydantic import ValidationError

from tradingagents.agents.context import get_instrument_context_from_state, get_language_instruction
from tradingagents.agents.schemas import ResearchPlan, render_research_plan
from tradingagents.agents.structured import (
    NO_EXTERNAL_TOOLS,
    bind_structured,
    invoke_structured_or_freetext,
)
from tradingagents.dataflows.config import get_config


# Content-validation failure for the opt-in (``research_enabled``) path. Raised
# when the model's reply does not carry a usable plan; the node surfaces it
# instead of issuing another request, switching to free text, or substituting a
# rating.
class ResearchPlanValidationError(ValueError):
    """The Research Manager's reply failed content validation."""


# The three labelled sections the plan is written in, in the required order.
_SECTION_LABELS = ("Recommendation", "Rationale", "Strategic Actions")
_SECTION_RE = re.compile(
    r"^[ \t]*(?:\*\*)?(Recommendation|Rationale|Strategic Actions)(?:\*\*)?[ \t]*:[ \t]*",
    re.IGNORECASE | re.MULTILINE,
)


def _validate_research_plan(plan: ResearchPlan) -> None:
    """Require a non-blank rationale and strategic actions on a parsed plan.

    The rating is enforced by the schema's enum during parsing; this checks the
    free-text fields, which the schema accepts as empty strings.
    """
    if not (plan.rationale or "").strip():
        raise ResearchPlanValidationError("Research Manager rationale is blank")
    if not (plan.strategic_actions or "").strip():
        raise ResearchPlanValidationError("Research Manager strategic actions are blank")


def _parse_research_text(text: str) -> ResearchPlan:
    """Parse a plain-text plan into a ``ResearchPlan``, enforcing the section contract.

    The reply must carry exactly one ``Recommendation``, ``Rationale`` and
    ``Strategic Actions`` heading, in that order. Bodies may span multiple lines
    and run until the next heading or the end of the reply. The parsed fields go
    through the same schema and content validator as a native structured reply.
    """
    matches = list(_SECTION_RE.finditer(text or ""))
    labels = [m.group(1).title() for m in matches]
    expected = list(_SECTION_LABELS)
    if labels != expected:
        raise ResearchPlanValidationError(
            f"Research Manager reply must have exactly one each of "
            f"{', '.join(_SECTION_LABELS)} in that order; found {labels or 'none'}"
        )

    bodies = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        bodies.append(text[match.end():end].strip())
    recommendation, rationale, strategic_actions = bodies

    try:
        plan = ResearchPlan(
            recommendation=recommendation,
            rationale=rationale,
            strategic_actions=strategic_actions,
        )
    except ValidationError as exc:
        raise ResearchPlanValidationError(
            f"Research Manager reply has an invalid recommendation: {recommendation!r}"
        ) from exc
    _validate_research_plan(plan)
    return plan


def _invoke_plan(structured_llm, llm, prompt: str) -> ResearchPlan:
    """Produce and content-validate one plan on the selected output route.

    A native structured reply is used when the provider supports it; otherwise
    the plain-text reply is parsed and its section contract enforced. Content
    failures raise ``ResearchPlanValidationError``; runtime errors (e.g. a
    provider timeout) propagate unchanged.
    """
    if structured_llm is not None:
        plan = structured_llm.invoke(prompt)
    else:
        plan = _parse_research_text(llm.invoke(prompt).content)
    _validate_research_plan(plan)
    return plan


def _repair_prompt(prompt: str, problem: str) -> str:
    """The original research prompt plus the specific validation failure to fix."""
    return f"""{prompt}

---

**Your previous reply failed validation:** {problem}

Rewrite the complete investment plan. Keep the same research evidence and the
required section order, and correct the problem above."""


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
            # Opt-in path: prefer the model's native structured reply and validate
            # its content at this boundary. When the provider explicitly lacks
            # structured support, fall back to plain text on this same first call
            # and validate the text's section contract instead. A reply that
            # fails content validation earns exactly one repair request on the
            # same route; there is no third call and no substituted rating. A
            # provider timeout or other runtime error from either call
            # propagates unchanged.
            try:
                plan = _invoke_plan(structured_llm, llm, prompt)
            except ResearchPlanValidationError as failure:
                plan = _invoke_plan(structured_llm, llm, _repair_prompt(prompt, str(failure)))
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
