"""Stage 2 internal enhanced Research Manager plan.

The public ``ResearchPlan`` schema (recommendation / rationale / strategic
actions) stays unchanged so rendering, storage and downstream consumers see the
same three-section ``investment_plan``. The enhanced (``research_enabled``) path
binds a richer internal model instead: the same three core fields plus the
Stage 2 ``evidence_references`` and ``dispositions`` the Manager must supply.

After validation the enhanced model is converted to the original
``ResearchPlan`` via :func:`to_research_plan` for rendering, so the public
output never changes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, Field

from tradingagents.agents.schemas import PortfolioRating, ResearchPlan

DispositionStance = Literal["agree", "oppose", "unresolved"]
ActionDirection = Literal["increase", "maintain", "reduce", "exit_or_avoid"]


class ManagerDisposition(BaseModel):
    """The Manager's own stance on one disposition-eligible claim.

    ``claim_id`` names an eligible high-priority claim; ``disposition`` is the
    Manager's independent judgement (agree / oppose / unresolved), not a copy of
    the researcher's recorded response; ``reason`` must be nonblank.
    """

    claim_id: str = Field(description="An eligible high-priority claim id, e.g. bull-claim-00.")
    disposition: DispositionStance = Field(
        description="The Manager's stance: agree, oppose or unresolved."
    )
    reason: str = Field(description="A short, nonblank justification for the stance.")


class EnhancedResearchPlan(BaseModel):
    """Stage 2 internal structured reply; converted to ``ResearchPlan`` for output."""

    recommendation: PortfolioRating = Field(
        description=(
            "The investment recommendation. Exactly one of Buy / Overweight / "
            "Hold / Underweight / Sell. Conflicting arguments alone are not a "
            "reason to Hold: commit to the stronger side. Choose Hold only when "
            "the evidence is balanced or too thin to support a call."
        ),
    )
    rationale: str = Field(
        description=(
            "Conversational summary of the key points from both sides of the "
            "debate, ending with which arguments led to the recommendation."
        ),
    )
    strategic_actions: str = Field(
        description=(
            "Concrete steps for the trader, including sizing guidance relative to "
            "a standard allocation."
        ),
    )
    action_direction: ActionDirection | None = Field(
        default=None,
        description=(
            "The strategic-action direction consistent with the recommendation: "
            "increase for Buy/Overweight, maintain for Hold, reduce for "
            "Underweight, exit_or_avoid for Sell."
        ),
    )
    evidence_references: list[str] = Field(
        default_factory=list,
        description=(
            "The accepted claim ids and shared-brief evidence ids this plan "
            "relies on. Only accepted claims and valid evidence ids are allowed; "
            "unresolved claims cannot be cited as accepted evidence."
        ),
    )
    dispositions: list[ManagerDisposition] = Field(
        default_factory=list,
        description=(
            "Exactly one disposition with a nonblank reason for every eligible "
            "high-priority claim named in the research evidence handoff."
        ),
    )


def to_research_plan(plan: EnhancedResearchPlan) -> ResearchPlan:
    """Convert an enhanced plan to the public three-field ``ResearchPlan``."""
    return ResearchPlan(
        recommendation=plan.recommendation,
        rationale=plan.rationale,
        strategic_actions=plan.strategic_actions,
    )


# Appended to the enhanced Manager prompt in text mode so a provider without
# native structured output returns a parseable JSON object carrying the same
# evidence references and dispositions as the structured schema.
TEXT_ENHANCED_INSTRUCTIONS = (
    "Respond with a single JSON object and nothing else, in this exact shape:\n"
    "{\n"
    '  "recommendation": "Buy" | "Overweight" | "Hold" | "Underweight" | "Sell",\n'
    '  "rationale": "<which arguments decided it>",\n'
    '  "strategic_actions": "<concrete steps for the trader>",\n'
    '  "action_direction": "increase" | "maintain" | "reduce" | "exit_or_avoid",\n'
    '  "evidence_references": ["<accepted claim id or shared-brief evidence id>"],\n'
    '  "dispositions": [\n'
    "    {\n"
    '      "claim_id": "<eligible high-priority claim id>",\n'
    '      "disposition": "agree" | "oppose" | "unresolved",\n'
    '      "reason": "<short justification>"\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "Rules: cite only accepted claim ids and shared-brief evidence ids in "
    "`evidence_references`; a directional recommendation must cite at least one "
    "non-partial source, while a Hold may cite none. Give exactly one "
    "disposition with a nonblank reason for each eligible high-priority claim. "
    "`action_direction` must match the recommendation: increase for Buy/Overweight, "
    "maintain for Hold, reduce for Underweight, exit_or_avoid for Sell. "
    "Do not add any text outside the JSON object."
)


def parse_enhanced_plan_json(text: str) -> EnhancedResearchPlan:
    """Parse a JSON text reply into an ``EnhancedResearchPlan``.

    Raises ``ValueError`` (including pydantic ``ValidationError`` and
    ``json.JSONDecodeError``) when the reply is not one usable JSON object; the
    caller turns that into its content-validation failure.
    """
    data = json.loads(text)
    if not isinstance(data, Mapping):
        raise ValueError("enhanced manager reply is not a JSON object")
    return EnhancedResearchPlan.model_validate(dict(data))
