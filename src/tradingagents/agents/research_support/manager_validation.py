"""Stage 2 Manager evidence-reference and disposition validation.

The enhanced Research Manager result is checked here, deterministically and
without a model call, against the research brief it was given:

- ``evidence_references`` may name only a known accepted claim id or a valid
  shared-brief evidence id;
- every eligible high-priority claim must carry exactly one disposition with a
  nonblank reason;
- missing, duplicate, unknown or contradictory dispositions are rejected;
- a directional recommendation may not rest on supporting-only partial evidence
  alone.

Validation returns the list of human-readable problems (empty means valid). The
caller (the Research Manager node) turns a non-empty list into its existing
content-validation error, so the same single repair attempt and programmatic Hold
apply. Runtime failures never reach this module; they propagate unchanged.
Action-direction mapping, persistence, convergence and audit events are out of
scope.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from tradingagents.agents.schemas import ManagerDisposition, PortfolioRating, ResearchPlan

_RESEARCHERS = ("bull", "bear")
_STANCES = frozenset({"agree", "oppose", "unresolved"})
_DIRECTIONAL = frozenset(
    {PortfolioRating.BUY, PortfolioRating.OVERWEIGHT,
     PortfolioRating.UNDERWEIGHT, PortfolioRating.SELL}
)


@dataclass(frozen=True)
class ManagerRequirements:
    """The ids a Manager plan must respect, derived from ``research_state``.

    ``eligible_high_ids`` are the high-priority accepted/unresolved researcher
    claims that each need one disposition. ``known_claim_ids`` are every accepted
    researcher claim id; ``valid_evidence_ids`` are the brief's evidence ids.
    ``recorded_stance`` maps a claim id to the stance recorded for it (used to
    reject a contradictory disposition). ``supporting_report_keys`` are report
    keys flagged supporting-only in the brief. ``active`` is false when there is
    nothing to validate (no brief), so a legacy plan is accepted unchanged.
    """

    eligible_high_ids: tuple[str, ...] = ()
    known_claim_ids: frozenset[str] = frozenset()
    valid_evidence_ids: frozenset[str] = frozenset()
    recorded_stance: dict[str, str] = field(default_factory=dict)
    supporting_report_keys: frozenset[str] = frozenset()
    active: bool = False


def _researcher_claims(research_state: Mapping) -> list[Mapping]:
    """Accepted/unresolved claims from the bull and bear records, in order."""
    claims = []
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") not in _RESEARCHERS:
            continue
        for bucket in ("accepted", "unresolved"):
            for claim in record.get(bucket, []):
                if isinstance(claim, Mapping) and claim.get("id"):
                    claims.append(claim)
    return claims


def _recorded_stances(research_state: Mapping) -> dict[str, str]:
    """The first valid recorded stance per claim id, from assignment responses."""
    stances: dict[str, str] = {}
    for entry in research_state.get("assignment_responses") or []:
        if not isinstance(entry, Mapping):
            continue
        for response in entry.get("responses", []):
            if not isinstance(response, Mapping):
                continue
            target = response.get("target")
            stance = response.get("stance")
            if isinstance(target, str) and target and stance in _STANCES:
                stances.setdefault(target, stance)
    return stances


def manager_requirements(research_state) -> ManagerRequirements:
    """Derive the validation requirements from ``research_state`` (read-only).

    A missing or non-mapping brief yields an inactive requirement set, so a
    legacy plan (no research brief) is not forced to carry dispositions.
    """
    if not isinstance(research_state, Mapping):
        return ManagerRequirements(active=False)

    claims = _researcher_claims(research_state)
    known = frozenset(str(c["id"]) for c in claims if c.get("id"))
    high = tuple(
        str(c["id"]) for c in claims if c.get("priority") == "high" and c.get("id")
    )

    valid_evidence = frozenset(
        str(ref["id"])
        for ref in research_state.get("evidence_refs") or []
        if isinstance(ref, Mapping) and ref.get("id")
    )
    supporting = frozenset(
        str(ref.get("report"))
        for ref in research_state.get("evidence_refs") or []
        if isinstance(ref, Mapping) and ref.get("supporting") and ref.get("report")
    )
    active = bool(known or valid_evidence)
    return ManagerRequirements(
        eligible_high_ids=high,
        known_claim_ids=known,
        valid_evidence_ids=valid_evidence,
        recorded_stance=_recorded_stances(research_state),
        supporting_report_keys=supporting,
        active=active,
    )


def _report_of(reference: str, requirements: ManagerRequirements) -> str | None:
    """The report key an evidence id encodes (``<report>:<start>-<end>``), if any."""
    if reference in requirements.valid_evidence_ids and ":" in reference:
        return reference.split(":", 1)[0]
    return None


def _check_references(plan: ResearchPlan, req: ManagerRequirements) -> list[str]:
    problems = []
    allowed = req.known_claim_ids | req.valid_evidence_ids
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


def _check_dispositions(plan: ResearchPlan, req: ManagerRequirements) -> list[str]:
    problems = []
    seen: dict[str, str] = {}
    for entry in plan.dispositions:
        if not isinstance(entry, ManagerDisposition):
            problems.append("disposition entry is malformed")
            continue
        claim_id = entry.claim_id
        if claim_id not in req.eligible_high_ids:
            problems.append(
                f"disposition for {claim_id!r} is not an eligible high-priority claim"
            )
            continue
        if claim_id in seen:
            problems.append(f"duplicate disposition for {claim_id!r}")
            continue
        seen[claim_id] = entry.disposition
        if not isinstance(entry.reason, str) or not entry.reason.strip():
            problems.append(f"disposition for {claim_id!r} has a blank reason")
        recorded = req.recorded_stance.get(claim_id)
        if recorded is not None and entry.disposition != recorded:
            problems.append(
                f"disposition for {claim_id!r} contradicts the recorded "
                f"{recorded!r} response"
            )
    for claim_id in req.eligible_high_ids:
        if claim_id not in seen:
            problems.append(
                f"missing disposition for eligible high-priority claim {claim_id!r}"
            )
    return problems


def _check_supporting_only(
    plan: ResearchPlan, req: ManagerRequirements, research_state, claims_by_id
) -> list[str]:
    """Reject a directional plan whose cited evidence is supporting-only partial.

    The cited reports come from the plan's ``evidence_references`` evidence ids
    and from the brief evidence of any referenced accepted claims. When at least
    one report is cited and every cited report is supporting-only, a directional
    recommendation is not allowed; a Hold is.
    """
    if plan.recommendation not in _DIRECTIONAL:
        return []
    cited_reports: set[str] = set()
    for reference in plan.evidence_references:
        report = _report_of(reference, req)
        if report is not None:
            cited_reports.add(report)
        claim = claims_by_id.get(reference)
        if claim is not None:
            for evidence_id in claim.get("evidence_ids", []):
                if evidence_id in req.valid_evidence_ids and ":" in evidence_id:
                    cited_reports.add(evidence_id.split(":", 1)[0])
    if not cited_reports:
        return []
    if cited_reports <= req.supporting_report_keys:
        return [
            "directional recommendation relies only on supporting-only partial "
            "evidence; cite a non-partial report or recommend Hold"
        ]
    return []


def validate_manager_plan(plan: ResearchPlan, requirements: ManagerRequirements,
                          research_state=None) -> list[str]:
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
    claims_by_id = {}
    if isinstance(research_state, Mapping):
        for claim in _researcher_claims(research_state):
            claims_by_id[str(claim["id"])] = claim
    problems.extend(_check_supporting_only(plan, requirements, research_state, claims_by_id))
    return problems
