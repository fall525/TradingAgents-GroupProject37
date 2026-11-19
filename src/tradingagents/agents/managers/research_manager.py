"""Research Manager: turns the bull/bear debate into a structured investment plan for the trader."""

from __future__ import annotations

import re

from pydantic import ValidationError

from tradingagents.agents.context import get_instrument_context_from_state, get_language_instruction
from tradingagents.agents.research_support.manager_validation import (
    ManagerRequirements,
    manager_requirements,
    validate_manager_plan,
)
from tradingagents.agents.research_support.quality import evaluate_analyst_quality
from tradingagents.agents.research_support.research_state import render_manager_evidence_block
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan, render_research_plan
from tradingagents.agents.structured import (
    NO_EXTERNAL_TOOLS,
    bind_structured,
    invoke_structured,
    invoke_structured_or_freetext,
)
from tradingagents.dataflows.config import get_config
from tradingagents.guardrails import render_quality_summary
from tradingagents.message_content import extract_visible_text
from tradingagents.reliability import ErrorCategory, record_fallback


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


def _validate_research_plan(
    plan: ResearchPlan,
    requirements: ManagerRequirements | None = None,
    research_state=None,
) -> None:
    """Require a non-blank rationale and strategic actions on a parsed plan.

    The rating is enforced by the schema's enum during parsing; this checks the
    free-text fields, which the schema accepts as empty strings. It also rejects
    a section heading embedded in the ``rationale`` or ``strategic_actions``
    body: rendered, such a heading would duplicate one of the three sections, so
    the plan would no longer carry exactly one Recommendation, Rationale and
    Strategic Actions in order. Line endings are normalized to LF first, so a
    heading preceded by a standalone CR (or CRLF) is still caught.

    When a ``requirements`` set from an active research brief is supplied, the
    Stage 2 evidence-reference and disposition rules are enforced too; any
    problem surfaces as the same content-validation error so the existing repair
    and programmatic-Hold budget applies.
    """
    if not (plan.rationale or "").strip():
        raise ResearchPlanValidationError("Research Manager rationale is blank")
    if not (plan.strategic_actions or "").strip():
        raise ResearchPlanValidationError("Research Manager strategic actions are blank")
    for field in ("rationale", "strategic_actions"):
        value = (getattr(plan, field) or "").replace("\r\n", "\n").replace("\r", "\n")
        embedded = [m.group(1).title() for m in _SECTION_RE.finditer(value)]
        if embedded:
            raise ResearchPlanValidationError(
                f"Research Manager {field} contains an extra section heading "
                f"({', '.join(embedded)}); reply must have exactly one each of "
                f"{', '.join(_SECTION_LABELS)} in that order"
            )
    if requirements is not None:
        problems = validate_manager_plan(plan, requirements, research_state)
        if problems:
            raise ResearchPlanValidationError(
                "Research Manager reply failed evidence/disposition validation: "
                + "; ".join(problems)
            )


def _parse_research_text(
    text: str,
    requirements: ManagerRequirements | None = None,
    research_state=None,
) -> ResearchPlan:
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
    _validate_research_plan(plan, requirements, research_state)
    return plan


def _validate_structured_reply(
    structured_llm,
    prompt: str,
    requirements: ManagerRequirements | None = None,
    research_state=None,
) -> ResearchPlan | None:
    """One native structured call; a known parse miss returns None, runtime errors raise.

    Uses ``invoke_structured`` so a schema-parse failure is the eligible technical
    miss that may switch to text, while a timeout or other runtime failure
    propagates unchanged.
    """
    plan = invoke_structured(structured_llm, prompt, "Research Manager")
    if plan is not None:
        _validate_research_plan(plan, requirements, research_state)
    return plan


def _validate_text_reply(
    llm, prompt: str, requirements: ManagerRequirements | None = None,
    research_state=None,
) -> ResearchPlan:
    """One plain-text call, parsed and validated against the section contract."""
    return _parse_research_text(
        extract_visible_text(llm.invoke(prompt).content), requirements, research_state
    )


def _repair_prompt(prompt: str, problem: str) -> str:
    """The original research prompt plus the specific validation failure to fix."""
    return f"""{prompt}

---

**Your previous reply failed validation:** {problem}

Rewrite the complete investment plan. Keep the same research evidence and the
required section order, and correct the problem above."""


def _quality_instructions(state) -> str:
    """Concise handling rules for excluded, partial, and unknown analyst reports.

    Uses the shared Stage 2 evaluator so the rules match the material the Bull
    and Bear researchers were given. Absent or unreadable ``analyst_quality`` is
    not skipped: the evaluator classifies every report as unverified, so the
    Manager is told those reports are unknown, never healthy. Returns "" only
    when every report is present and plain evidence (nothing to constrain).
    """
    reports = {
        "market_report": state.get("market_report", ""),
        "sentiment_report": state.get("sentiment_report", ""),
        "news_report": state.get("news_report", ""),
        "fundamentals_report": state.get("fundamentals_report", ""),
    }
    quality = state.get("analyst_quality")
    if not isinstance(quality, dict):
        quality = {}
    results = evaluate_analyst_quality(
        quality,
        reports,
        symbol=state.get("company_of_interest"),
        trade_date=state.get("trade_date"),
    )
    excluded = [r["analyst"] for r in results if r["decision"] == "excluded"]
    partial = [r["analyst"] for r in results if r["decision"] == "supporting"]
    unknown = [r["analyst"] for r in results if r["decision"] == "unverified"]
    if not (excluded or partial or unknown):
        return ""

    lines = ["**Analyst report quality (apply these constraints):**"]
    if excluded:
        lines.append(
            f"- Excluded (report-level error or missing): {', '.join(excluded)}. "
            "Do not use these reports as directional evidence."
        )
    if partial:
        lines.append(
            f"- Partial: {', '.join(partial)}. Treat as supporting context only; "
            "lower weight, cite its source or coverage limit, and do not let it support "
            "a direction on its own."
        )
    if unknown:
        lines.append(
            f"- Unknown/unverified: {', '.join(unknown)}. Treat as missing, not healthy; "
            "do not use as evidence."
        )
    return "\n".join(lines)


def _programmatic_hold(failure: ResearchPlanValidationError) -> ResearchPlan:
    """A Hold built after both model replies failed content validation.

    It uses no model call and records no technical fallback: the run is told, in
    the plan itself, that both replies were unusable and when to reassess. A
    valid model-generated Hold is never routed here and keeps its own rationale.
    """
    return ResearchPlan(
        recommendation=PortfolioRating.HOLD,
        rationale=(
            "The Research Manager's plan could not be validated, so no directional "
            f"call is justified this round. Validation failure: {failure}."
        ),
        strategic_actions=(
            "Maintain the current position until a valid investment plan can be "
            "produced. Reassess once a clear bull/bear case can be established from "
            "the analyst reports and the debate."
        ),
    )


def _produce_plan(
    structured_llm, llm, prompt: str, enabled_without_structured: bool,
    requirements: ManagerRequirements | None = None, research_state=None,
) -> ResearchPlan:
    """Produce a validated plan within a two-call budget.

    When the provider lacks structured support entirely, the text route is
    selected: the eligible structured_unsupported switch is recorded once, and the
    first text reply gets one same-route repair if it fails content validation
    (the repair records nothing further). Otherwise the first call is native
    structured:

    - a valid reply is returned;
    - a content-validation failure earns one repair on the same structured route;
      if that repair returns no parseable plan (a parse miss) both calls are spent
      without a usable plan and a programmatic Hold is returned;
    - a known schema-parse failure is a technical miss: the second call switches
      once to plain text, and that text is validated; if the text is also invalid
      both calls are spent and a programmatic Hold is returned.

    A timeout or other runtime failure from either call propagates unchanged and
    never switches to text.
    """
    if enabled_without_structured:
        # Selecting text because the provider cannot serve structured output.
        record_fallback(
            component="Research Manager",
            operation="invoke_structured_or_freetext",
            from_target="structured",
            to_target="free_text",
            reason_category=ErrorCategory.STRUCTURED_UNSUPPORTED,
            guarantee_degraded=True,
        )
        try:
            return _validate_text_reply(llm, prompt, requirements, research_state)
        except ResearchPlanValidationError as failure:
            # One same-route text repair; the switch is already recorded above.
            try:
                return _validate_text_reply(
                    llm, _repair_prompt(prompt, str(failure)), requirements, research_state
                )
            except ResearchPlanValidationError as repair_failure:
                # Both text replies failed content validation: a programmatic Hold
                # adds no model call and no fallback record.
                return _programmatic_hold(repair_failure)

    try:
        plan = _validate_structured_reply(structured_llm, prompt, requirements, research_state)
    except ResearchPlanValidationError as failure:
        # Content failure: one repair on the same structured route. A parse miss on
        # the repair spends the budget without a usable plan, so a programmatic
        # Hold is returned (no third call, no text switch, no fallback record).
        try:
            repaired = _validate_structured_reply(
                structured_llm, _repair_prompt(prompt, str(failure)),
                requirements, research_state,
            )
        except ResearchPlanValidationError as repair_failure:
            # Both structured replies failed content validation: programmatic Hold.
            return _programmatic_hold(repair_failure)
        if repaired is None:
            return _programmatic_hold(failure)
        return repaired

    if plan is not None:
        return plan

    # Known schema-parse miss: this is the second and final call. Record the
    # eligible structured -> free-text switch once, then validate the text. If the
    # text is also invalid, both calls are spent and a programmatic Hold is
    # returned (the switch is still recorded once).
    record_fallback(
        component="Research Manager",
        operation="invoke_structured_or_freetext",
        from_target="structured",
        to_target="free_text",
        reason_category=ErrorCategory.SCHEMA_PARSE,
        guarantee_degraded=True,
    )
    try:
        return _validate_text_reply(llm, prompt, requirements, research_state)
    except ResearchPlanValidationError as failure:
        return _programmatic_hold(failure)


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
            # its content at this boundary. A provider that explicitly lacks
            # structured support uses plain text on the first call. Within a
            # two-call budget, a content failure earns one repair on the same
            # route and a known schema-parse miss switches once to text (recorded
            # as the eligible technical switch); a text call is never repaired.
            # There is no third call and no substituted rating. A provider
            # timeout or other runtime error from either call propagates
            # unchanged and never switches to text.
            #
            # The quality constraints and the Stage 1 summary are appended once to
            # the base prompt; the same prompt carries into every repair, so the
            # constraints stay in effect without repeating the summary.
            quality_rules = _quality_instructions(state)
            if quality_rules:
                prompt = f"{prompt}\n\n{quality_rules}"
            quality_block = render_quality_summary(state)
            # Stage 2 evidence handoff: a deterministic, model-free block built
            # from research_state. When present it carries the Stage 1 quality
            # limitations once, so the block is appended instead of the summary
            # alone; without research_state the summary is appended unchanged so
            # the quality text never duplicates.
            research_state = state.get("research_state")
            evidence_block = render_manager_evidence_block(
                research_state, quality_block=quality_block
            )
            if evidence_block:
                prompt = f"{prompt}\n\n{evidence_block}"
            elif quality_block:
                prompt = f"{prompt}\n\n{quality_block}"
            # Stage 2 evidence-reference and disposition requirements, derived
            # read-only from the same research brief. A legacy run with no brief
            # yields an inactive set, so its plan is validated as before.
            requirements = manager_requirements(research_state)
            plan = _produce_plan(
                structured_llm, llm, prompt, structured_llm is None,
                requirements, research_state,
            )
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
