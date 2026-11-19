"""Stage 2 Manager evidence-reference and disposition validation.

The enhanced Research Manager result (an :class:`EnhancedResearchPlan`) is checked
here, deterministically and without a model call, against the research brief it
was given:

- ``evidence_references`` may cite only a known *accepted* claim id or a valid
  shared-brief evidence id; unresolved claims are disposition-eligible but are
  not accepted evidence and cannot be cited;
- every disposition-eligible high-priority claim (accepted or unresolved) must
  carry exactly one disposition with a nonblank reason;
- missing, duplicate, unknown or conflicting (repeated claim id) dispositions are
  rejected; the Manager may independently agree, oppose or leave a claim
  unresolved regardless of the prior researcher response;
- a directional recommendation must cite at least one eligible non-supporting-only
  source; a Hold may cite none.

Validation returns the list of human-readable problems (empty means valid). The
caller (the Research Manager node) turns a non-empty list into its existing
content-validation error, so the same single repair attempt and programmatic Hold
apply. Runtime failures never reach this module; they propagate unchanged.
Action-direction mapping, persistence, convergence and audit events are out of
scope.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from tradingagents.agents.research_support.manager_plan import (
    EnhancedResearchPlan,
    ManagerDisposition,
)
from tradingagents.agents.schemas import PortfolioRating

_RESEARCHERS = ("bull", "bear")
_DIRECTIONAL = frozenset(
    {PortfolioRating.BUY, PortfolioRating.OVERWEIGHT,
     PortfolioRating.UNDERWEIGHT, PortfolioRating.SELL}
)

# The strategic-action direction each recommendation must carry. Applied only on
# the active enhanced path so a legacy plan without a brief is unaffected.
ACTION_DIRECTION_BY_RATING = {
    PortfolioRating.BUY: "increase",
    PortfolioRating.OVERWEIGHT: "increase",
    PortfolioRating.HOLD: "maintain",
    PortfolioRating.UNDERWEIGHT: "reduce",
    PortfolioRating.SELL: "exit_or_avoid",
}


@dataclass(frozen=True)
class ManagerRequirements:
    """The ids a Manager plan must respect, derived from ``research_state``.

    ``accepted_claim_ids`` are every *accepted* researcher claim id: the only
    claim ids citeable as evidence. ``disposition_claim_ids`` are the eligible
    high-priority claims (accepted or unresolved) that each need one
    disposition. ``valid_evidence_ids`` are the brief's evidence ids.
    ``non_supporting_evidence_ids`` are the evidence ids whose report is not
    supporting-only, used by the directional-source rule. ``supporting_claim_ids``
    are accepted claims whose own evidence is supporting-only. ``active`` is false
    when there is no brief, so a legacy plan is accepted unchanged.
    """

    accepted_claim_ids: frozenset[str] = frozenset()
    disposition_claim_ids: tuple[str, ...] = ()
    valid_evidence_ids: frozenset[str] = frozenset()
    non_supporting_evidence_ids: frozenset[str] = frozenset()
    supporting_claim_ids: frozenset[str] = frozenset()
    active: bool = False


def _researcher_records(research_state: Mapping):
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") not in _RESEARCHERS:
            continue
        yield record


def manager_requirements(research_state) -> ManagerRequirements:
    """Derive the validation requirements from ``research_state`` (read-only).

    A missing or non-mapping brief yields an inactive requirement set, so a
    legacy plan (no research brief) is not forced to carry dispositions.
    """
    if not isinstance(research_state, Mapping):
        return ManagerRequirements(active=False)

    accepted_ids: set[str] = set()
    disposition_ids: list[str] = []
    supporting_claim_ids: set[str] = set()
    evidence_refs = [
        ref for ref in research_state.get("evidence_refs") or []
        if isinstance(ref, Mapping) and ref.get("id")
    ]
    supporting_report_keys = {
        str(ref.get("report")) for ref in evidence_refs if ref.get("supporting")
    }
    valid_evidence = {str(ref["id"]) for ref in evidence_refs}
    non_supporting_evidence = {
        str(ref["id"]) for ref in evidence_refs if not ref.get("supporting")
    }

    for record in _researcher_records(research_state):
        for claim in record.get("accepted", []):
            if not (isinstance(claim, Mapping) and claim.get("id")):
                continue
            cid = str(claim["id"])
            accepted_ids.add(cid)
            if claim.get("priority") == "high":
                disposition_ids.append(cid)
            if any(
                str(ref_id).split(":", 1)[0] in supporting_report_keys
                for ref_id in claim.get("evidence_ids", [])
            ):
                supporting_claim_ids.add(cid)
        for claim in record.get("unresolved", []):
            if not (isinstance(claim, Mapping) and claim.get("id")):
                continue
            if claim.get("priority") == "high":
                disposition_ids.append(str(claim["id"]))

    active = bool(accepted_ids or valid_evidence)
    return ManagerRequirements(
        accepted_claim_ids=frozenset(accepted_ids),
        disposition_claim_ids=tuple(disposition_ids),
        valid_evidence_ids=frozenset(valid_evidence),
        non_supporting_evidence_ids=frozenset(non_supporting_evidence),
        supporting_claim_ids=frozenset(supporting_claim_ids),
        active=active,
    )


def _check_references(plan: EnhancedResearchPlan, req: ManagerRequirements) -> list[str]:
    problems = []
    allowed = req.accepted_claim_ids | req.valid_evidence_ids
    for reference in plan.evidence_references:
        if not isinstance(reference, str) or not reference.strip():
            problems.append("evidence reference is blank")
            continue
        if reference not in allowed:
            problems.append(
                f"evidence reference {reference!r} is not a known accepted claim "
                "or valid evidence id"
            )
    return problems


def _check_dispositions(plan: EnhancedResearchPlan, req: ManagerRequirements) -> list[str]:
    problems = []
    seen: set[str] = set()
    eligible = set(req.disposition_claim_ids)
    for entry in plan.dispositions:
        if not isinstance(entry, ManagerDisposition):
            problems.append("disposition entry is malformed")
            continue
        claim_id = entry.claim_id
        if claim_id not in eligible:
            problems.append(
                f"disposition for {claim_id!r} is not an eligible high-priority claim"
            )
            continue
        if claim_id in seen:
            # A repeated claim id is a duplicate or conflicting entry; the
            # Manager must give exactly one stance per eligible claim.
            problems.append(f"duplicate or conflicting disposition for {claim_id!r}")
            continue
        seen.add(claim_id)
        if not isinstance(entry.reason, str) or not entry.reason.strip():
            problems.append(f"disposition for {claim_id!r} has a blank reason")
    for claim_id in req.disposition_claim_ids:
        if claim_id not in seen:
            problems.append(
                f"missing disposition for eligible high-priority claim {claim_id!r}"
            )
    return problems


def _check_directional_source(plan: EnhancedResearchPlan, req: ManagerRequirements) -> list[str]:
    """Require a directional plan to cite at least one non-supporting source.

    A cited source is eligible when an evidence id is non-supporting, or when it
    names an accepted claim whose own evidence is not supporting-only. A Hold is
    not constrained.
    """
    if plan.recommendation not in _DIRECTIONAL:
        return []
    for reference in plan.evidence_references:
        if reference in req.non_supporting_evidence_ids:
            return []
        if reference in req.accepted_claim_ids and reference not in req.supporting_claim_ids:
            return []
    return [
        "directional recommendation must cite at least one eligible "
        "non-supporting-only source; cite a non-partial accepted claim or "
        "evidence id, or recommend Hold"
    ]


def _check_action_direction(plan: EnhancedResearchPlan) -> list[str]:
    """Require the action direction to match the recommendation mapping.

    A missing direction or one that contradicts the recommendation is a content
    problem. The public three-section plan is unaffected; the direction is an
    internal consistency check only.
    """
    expected = ACTION_DIRECTION_BY_RATING.get(plan.recommendation)
    if expected is None:
        return []
    if plan.action_direction is None:
        return [
            f"action_direction is required for recommendation "
            f"{plan.recommendation.value!r}; expected {expected!r}"
        ]
    if plan.action_direction != expected:
        return [
            f"action_direction {plan.action_direction!r} contradicts recommendation "
            f"{plan.recommendation.value!r}; expected {expected!r}"
        ]
    return []


def validate_manager_plan(plan: EnhancedResearchPlan, requirements: ManagerRequirements) -> list[str]:
    """Return the validation problems for a plan, empty when it is valid.

    Only active requirement sets (a real research brief) are enforced, so a
    legacy plan without a brief is accepted unchanged. Deterministic and
    read-only.
    """
    if not requirements.active:
        return []
    problems: list[str] = []
    problems.extend(_check_references(plan, requirements))
    problems.extend(_check_dispositions(plan, requirements))
    problems.extend(_check_directional_source(plan, requirements))
    problems.extend(_check_action_direction(plan))
    return problems
