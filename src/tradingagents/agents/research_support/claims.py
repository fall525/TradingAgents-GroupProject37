"""S2-S-1: enhanced opening claims for the Bull and Bear researchers.

Each enhanced opening turn records the claims made in the model's reply against
the same shared research brief that both opening prompts display. This module:

- assigns stable claim ids in code (``{analyst}-claim-NN``), never trusting the
  model for identity;
- validates every supplied citation against the brief's ``evidence_refs``: an id
  not in the brief is ``unknown_evidence_id``; a plausible citation to a report
  that was filtered out of the brief is ``ineligible_evidence_id``;
- requires at least one eligible citation for a ``fact`` (``no_evidence`` when
  missing) and keeps an uncited ``opinion`` as discussion/audit material only,
  never as accepted evidence;
- preserves the supporting-only rule: a claim citing a ``partial`` source is
  accepted but flagged ``supporting_only`` so it never counts as standalone
  evidence.

The enhanced opening makes exactly one model invocation, chosen *before* the
call: native structured output when supported, otherwise a text call whose reply
is validated as JSON. A malformed structured reply is a rejection after that
single call with no second invocation. Runtime exceptions propagate unchanged.

This step records opening claims only; downstream Manager consumption is a
separate step.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Literal

from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, ValidationError

from tradingagents.agents.research_support.fact_check import (
    check_claim,
    resolve_claim_refs,
)
from tradingagents.agents.research_support.research_state import (
    CANONICAL_REPORTS,
    claims_report_context,
    record_opening_claims,
)
from tradingagents.agents.structured import bind_structured
from tradingagents.dataflows.config import get_config
from tradingagents.reliability import ErrorCategory, record_fallback

CANONICAL_REPORTS_KEYS = tuple(report_key for _analyst, report_key in CANONICAL_REPORTS)

# S2-C-1: per-turn budget for *new* opening claims. Both limits are read from
# the run configuration and applied identically to the Bull and Bear researcher.
# A claim over either budget is rejected (with its text and a reason) rather than
# accepted; the limits apply only to new claims in the current opening turn and
# do not modify previously retained or historical claims.
DEFAULT_MAX_NEW_CLAIMS_PER_TURN = 3
DEFAULT_MAX_CLAIM_CHARS = 600
_MAX_NEW_CLAIMS_KEY = "research_max_new_claims_per_turn"
_MAX_CLAIM_CHARS_KEY = "research_max_claim_chars"


def _coerce_positive_int(value, name: str) -> int:
    """Coerce a config value to a positive int, raising ``ValueError`` otherwise.

    A numeric string (env/file config) is accepted; a bool, float, non-numeric
    string or ``None`` is rejected. A misspelled or non-positive budget must fail
    loudly instead of silently misconfiguring an unattended run.
    """
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive integer")
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def validate_claim_limits(
    max_new_claims_per_turn, max_claim_chars
) -> tuple[int, int]:
    """Validate both claim budgets, returning them as ``(count, chars)``.

    Raises ``ValueError`` if either is not a positive integer.
    """
    count = _coerce_positive_int(max_new_claims_per_turn, _MAX_NEW_CLAIMS_KEY)
    chars = _coerce_positive_int(max_claim_chars, _MAX_CLAIM_CHARS_KEY)
    return count, chars


def claim_limits() -> tuple[int, int]:
    """Read and validate the new-claim budgets from the run configuration.

    Absent keys fall back to ``DEFAULT_MAX_NEW_CLAIMS_PER_TURN`` (3) and
    ``DEFAULT_MAX_CLAIM_CHARS`` (600). Present-but-invalid values raise.
    """
    config = get_config()
    raw_count = config.get(_MAX_NEW_CLAIMS_KEY, DEFAULT_MAX_NEW_CLAIMS_PER_TURN)
    raw_chars = config.get(_MAX_CLAIM_CHARS_KEY, DEFAULT_MAX_CLAIM_CHARS)
    return validate_claim_limits(raw_count, raw_chars)

CLAIM_SCHEMA_VERSION = "1"

ClaimKind = Literal["fact", "opinion"]
ClaimPriority = Literal["high", "medium", "low"]
ClaimResponseStance = Literal["agree", "oppose", "unresolved"]

_KINDS = {"fact", "opinion"}
_PRIORITIES = {"high", "medium", "low"}

# Appended to the prompt in text mode so a provider without native structured
# output returns a parseable claims envelope rather than free-form prose.
TEXT_CLAIMS_INSTRUCTIONS = (
    "Respond with a single JSON object and nothing else, in this exact shape:\n"
    "{\n"
    '  "claims": [\n'
    "    {\n"
    '      "text": "<the claim, one sentence>",\n'
    '      "kind": "fact" | "opinion",\n'
    '      "priority": "high" | "medium" | "low",\n'
    '      "evidence_ids": ["<id from the shared brief, e.g. market_report:0-120>"]\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "Rules: each claim states its plain text in `text`; `kind` is `fact` or "
    "`opinion`; `priority` is `high`, `medium` or `low`; `evidence_ids` lists "
    "the shared-brief ids a fact rests on (a fact must cite at least one, an "
    "opinion may cite none). Do not add any text outside the JSON object."
)


class OpeningClaim(BaseModel):
    """One claim drafted by the model during an opening turn.

    The model supplies the text, kind, priority and any evidence ids it used;
    the record id is assigned in code by :func:`parse_opening_claims`.
    """

    text: str
    kind: ClaimKind
    priority: ClaimPriority
    evidence_ids: list[str] = []


class _ClaimResponse(BaseModel):
    """One validated agree/oppose/unresolved response to an assigned claim."""

    target: str
    stance: ClaimResponseStance
    reason: str = ""


class _ClaimsEnvelope(BaseModel):
    """The validated structured/text reply: a ``claims`` list plus optional responses.

    ``responses`` carries the agree/oppose/unresolved answers to the frozen
    cross-round assignment. It is declared here so a native structured reply that
    includes them keeps the field through ``original_reply`` (the provider payload
    is parsed into this schema). Openings leave it empty, so the opening contract
    is unchanged; only cross rounds populate it.
    """

    claims: list[dict]
    responses: list[_ClaimResponse] = []


# Appended to a cross-round prompt in text mode so a provider without native
# structured output returns both the claims and the required assignment
# responses in one JSON object.
TEXT_CROSS_ROUND_INSTRUCTIONS = (
    "Respond with a single JSON object and nothing else, in this exact shape:\n"
    "{\n"
    '  "claims": [\n'
    "    {\n"
    '      "text": "<the claim, one sentence>",\n'
    '      "kind": "fact" | "opinion",\n'
    '      "priority": "high" | "medium" | "low",\n'
    '      "evidence_ids": ["<id from the shared brief, e.g. market_report:0-120>"]\n'
    "    }\n"
    "  ],\n"
    '  "responses": [\n'
    "    {\n"
    '      "target": "<target-id from the assigned opposing claims>",\n'
    '      "stance": "agree" | "oppose" | "unresolved",\n'
    '      "reason": "<short justification, optional>"\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "Rules: each claim states its plain text in `text`; `kind` is `fact` or "
    "`opinion`; `priority` is `high`, `medium` or `low`; `evidence_ids` lists "
    "the shared-brief ids a fact rests on (a fact must cite at least one, an "
    "opinion may cite none). For `responses`, give exactly one entry for every "
    "assigned `target-id` with a `stance` of `agree`, `oppose` or `unresolved`. "
    "Do not add any text outside the JSON object."
)


def _ref_ids(evidence_refs: Sequence[Mapping]) -> set[str]:
    return {
        str(ref["id"])
        for ref in evidence_refs
        if isinstance(ref, Mapping) and ref.get("id")
    }


def _report_of(ref_id: str) -> str:
    """The report key encoded in an evidence id (``<report>:<start>-<end>``)."""
    return ref_id.split(":", 1)[0]


def _stance_of(analyst: str) -> str:
    """The directional stance a researcher takes, used for duplicate detection.

    The Bull researcher argues for the position (``bullish``), the Bear against
    it (``bearish``). An unknown analyst has no directional stance.
    """
    return {"bull": "bullish", "bear": "bearish"}.get(analyst, "neutral")


# Characters that carry meaning and must survive normalization: numbers, units,
# currency symbols, the percent and per-mille signs, the decimal point, and
# comparison operators and signs (``<`` ``>`` ``=`` ``+`` ``-`` ``≤`` ``≥``) so
# that "RSI > 58" and "RSI < 58" stay distinct and "5‰" never matches "5".
_NORMALIZE_STRIP = re.compile(r"[^\w\s%.$€£¥‰<>=+\-≤≥/]", re.UNICODE)
_WHITESPACE = re.compile(r"\s+")


def normalize_claim_text(text: str) -> str:
    """Normalize claim text for duplicate comparison, conservatively.

    Only casing and insignificant whitespace/in-word punctuation are folded.
    Negation words (``not``, ``no``, ``never`` ...), numbers (``58``, ``100.5``),
    units (``%``, ``‰``, currency symbols), signs (``+``/``-``) and comparison
    operators (``<`` ``>`` ``=`` ``≤`` ``≥``) are *kept verbatim*, so "RSI > 58"
    never collapses onto "RSI < 58", "RSI was not 58" never matches "RSI was 58",
    and "5%" or "5‰" never matches "5".
    """
    lowered = str(text).lower()
    kept = _NORMALIZE_STRIP.sub(" ", lowered)
    return _WHITESPACE.sub(" ", kept).strip()


def _duplicate_key(claim: Mapping) -> tuple[str, frozenset, str]:
    """The identity of a claim: stance, evidence-id set and normalized text."""
    return (
        claim["stance"],
        frozenset(claim.get("evidence_ids", [])),
        normalize_claim_text(claim.get("text", "")),
    )


def _coerce_draft(item) -> tuple[OpeningClaim | None, str | None]:
    """Coerce one raw claim dict into an ``OpeningClaim`` or a reject reason."""
    if isinstance(item, OpeningClaim):
        if not item.text.strip():
            return None, "missing_text"
        return item, None
    if not isinstance(item, Mapping):
        return None, "invalid_kind"
    text = item.get("text")
    kind = item.get("kind")
    priority = item.get("priority")
    evidence_ids = item.get("evidence_ids", [])
    if not isinstance(text, str) or not text.strip():
        return None, "missing_text"
    if kind not in _KINDS:
        return None, "invalid_kind"
    if priority not in _PRIORITIES:
        return None, "invalid_priority"
    if evidence_ids is None:
        evidence_ids = []
    if not isinstance(evidence_ids, list) or not all(
        isinstance(i, str) for i in evidence_ids
    ):
        return None, "invalid_evidence_ids"
    return OpeningClaim(
        text=text.strip(),
        kind=kind,
        priority=priority,
        evidence_ids=list(evidence_ids),
    ), None


def parse_opening_claims(
    drafts,
    evidence_refs: Sequence[Mapping],
    *,
    analyst: str,
    supporting_reports: set[str] | None = None,
    known_reports: set[str] | None = None,
    reports: Mapping | None = None,
    trade_date: str | None = None,
    max_new_claims_per_turn: int = DEFAULT_MAX_NEW_CLAIMS_PER_TURN,
    max_claim_chars: int = DEFAULT_MAX_CLAIM_CHARS,
    cross_round: int = 0,
) -> dict:
    """Validate drafts into accepted/duplicates/discussion/unresolved/rejected.

    ``evidence_refs`` is the exact brief the opening prompts displayed.
    ``supporting_reports`` names report keys that are ``partial`` (supporting
    only); a claim citing one is accepted with ``supporting_only=True``.
    ``known_reports`` lists every canonical report key: a citation whose report
    is a real report but is absent from the brief (filtered out) is
    ``ineligible_evidence_id``; anything else is ``unknown_evidence_id``.
    ``reports`` maps report keys to their original text so facts can be checked
    against the cited span. A ``conflict`` fact is excluded from accepted and
    rejected; an ``unverifiable`` fact is retained in ``unresolved``.

    A repeat of an accepted claim (same stance, evidence-id set and normalized
    text) is kept in ``duplicates`` with ``duplicate_of``, so only the original
    is exposed as accepted evidence and emitted once in the debate text.

    ``max_new_claims_per_turn`` bounds how many *new* claims are accepted this
    turn (default 3); every further claim is rejected with ``over_claim_budget``
    and its text, never dropped. ``max_claim_chars`` bounds each claim's text
    (default 600); a longer claim is rejected with ``over_claim_chars`` and its
    text. The budgets are validated here and never touch already-accepted claims.
    """
    max_new_claims_per_turn, max_claim_chars = validate_claim_limits(
        max_new_claims_per_turn, max_claim_chars
    )
    valid_ids = _ref_ids(evidence_refs)
    supporting = set(supporting_reports or set())
    for ref in evidence_refs:
        if isinstance(ref, Mapping) and ref.get("supporting") and ref.get("id"):
            supporting.add(_report_of(str(ref["id"])))
    known = set(known_reports) if known_reports else set(CANONICAL_REPORTS_KEYS)
    original_reports = reports if isinstance(reports, Mapping) else {}
    # Fact-checking needs the original report text to resolve cited spans. When
    # no report map is supplied there is no basis to check, so claims keep the
    # prior accept/discuss behaviour (a fact is never downgraded blindly).
    can_fact_check = isinstance(reports, Mapping) and bool(reports)

    accepted: list[dict] = []
    duplicates: list[dict] = []
    discussion: list[dict] = []
    unresolved: list[dict] = []
    rejected: list[dict] = []
    counter = 0
    # New claims retained this turn (accepted/discussion/unresolved). The budget
    # bounds this running count and applies only to new claims in the current
    # opening turn; it does not modify previously retained or historical claims.
    new_claims = 0
    stance = _stance_of(analyst)
    # Turn-aware id prefix: openings keep ``{analyst}-claim-NN`` (unchanged), while
    # a cross round prefixes the round so ids stay unique across the debate.
    claim_id_prefix = (
        f"{analyst}-claim" if cross_round <= 0 else f"{analyst}-r{cross_round}-claim"
    )
    # First accepted claim per (stance, evidence-id set, normalized text); a later
    # claim matching one of these is a duplicate and records its ``duplicate_of``.
    accepted_by_key: dict[tuple[str, frozenset, str], dict] = {}

    def _over_budget(index: int, text: str) -> dict:
        return {"index": index, "text": text, "reason": "over_claim_budget"}

    if isinstance(drafts, (OpeningClaim, Mapping)):
        iterable = [drafts]
    elif isinstance(drafts, (list, tuple)):
        iterable = drafts
    else:
        iterable = []

    for index, raw in enumerate(iterable):
        claim, reason = _coerce_draft(raw)
        if claim is None:
            rejected.append({"index": index, "reason": reason})
            continue

        # S2-C-1: a claim longer than the per-claim budget is rejected with its
        # text; it never enters accepted evidence.
        if len(claim.text) > max_claim_chars:
            rejected.append(
                {
                    "index": index,
                    "text": claim.text,
                    "reason": "over_claim_chars",
                }
            )
            continue

        # Every supplied citation must resolve to the brief. A citation to a
        # real report that was filtered out of the brief is ineligible, not
        # merely unknown.
        unknown = []
        ineligible = []
        for cid in claim.evidence_ids:
            if cid in valid_ids:
                continue
            if _report_of(cid) in known:
                ineligible.append(cid)
            else:
                unknown.append(cid)
        if unknown or ineligible:
            rejected.append(
                {
                    "index": index,
                    "reason": ("unknown_evidence_id" if unknown else "ineligible_evidence_id"),
                    "evidence_ids": unknown or ineligible,
                }
            )
            continue

        if claim.kind == "fact" and not claim.evidence_ids:
            rejected.append({"index": index, "reason": "no_evidence"})
            continue

        record = {
            "id": f"{claim_id_prefix}-{counter:02d}",
            "text": claim.text,
            "kind": claim.kind,
            "priority": claim.priority,
            "stance": stance,
            "evidence_ids": list(claim.evidence_ids),
            "supporting_only": any(
                _report_of(cid) in supporting for cid in claim.evidence_ids
            ),
        }
        counter += 1

        # Deterministic fact check against the cited original spans. This is a
        # separate verdict field, never folded into Stage 1 quality.
        if can_fact_check:
            resolved = resolve_claim_refs(
                claim.evidence_ids, evidence_refs, original_reports
            )
            fact_check = check_claim(claim.text, claim.kind, resolved, trade_date=trade_date)
        else:
            fact_check = {"verdict": "not_checked"}
        record["fact_check"] = fact_check

        if fact_check["verdict"] == "conflict":
            rejected.append(
                {
                    "index": index,
                    "reason": "fact_conflict",
                    "claim_id": record["id"],
                    "fact_check": fact_check,
                }
            )
            continue

        is_discussion = claim.kind == "opinion" and not claim.evidence_ids
        is_unresolved = claim.kind == "fact" and fact_check["verdict"] == "unverifiable"
        is_accepted = not (is_discussion or is_unresolved)

        # S2-D-2: detect a duplicate of an already-accepted claim *before* the
        # per-turn budget is charged. A duplicate stays in accepted for audit
        # (with ``duplicate_of``) but is not a new claim: it does not consume
        # ``max_new_claims_per_turn`` and cannot push a later unique claim over
        # the budget.
        duplicate_of = None
        key = None
        if is_accepted:
            key = _duplicate_key(record)
            original = accepted_by_key.get(key)
            if original is not None:
                duplicate_of = original["id"]

        # S2-C-1: only claims that are new (retained, non-duplicate) count
        # against the per-turn budget. Once the budget is spent, further new
        # claims are rejected with their text and a reason; previously retained
        # claims -- including duplicates -- are not modified.
        if duplicate_of is None:
            if new_claims >= max_new_claims_per_turn:
                rejected.append(_over_budget(index, claim.text))
                continue
            new_claims += 1
            # Only register a claim as an original after it is confirmed not to
            # be a duplicate AND passes the budget check, so a later matching
            # claim can never point ``duplicate_of`` at a rejected claim.
            if is_accepted:
                accepted_by_key[key] = record

        if is_discussion:
            discussion.append(record)
        elif is_unresolved:
            unresolved.append(record)
        elif duplicate_of is not None:
            # S2-D-2: a repeat is kept in the audit record (with ``duplicate_of``)
            # but is exposed only as a duplicate, never as accepted evidence, so
            # the original claim is the sole accepted entry and is emitted once in
            # the debate text.
            record["duplicate_of"] = duplicate_of
            duplicates.append(record)
        else:
            accepted.append(record)

    counted = (accepted, duplicates, discussion, unresolved)
    all_evidence_ids: set[str] = set()
    for bucket in counted:
        for entry in bucket:
            all_evidence_ids.update(entry.get("evidence_ids", []))
    # Total citation occurrences include repeat citations from duplicate claims;
    # unique evidence ids above count each id once.
    total_citations = sum(
        len(entry.get("evidence_ids", []))
        for bucket in counted
        for entry in bucket
    )

    return {
        "accepted": accepted,
        "duplicates": duplicates,
        "discussion": discussion,
        "unresolved": unresolved,
        "rejected": rejected,
        "unique_evidence_ids": len(all_evidence_ids),
        "total_citations": total_citations,
    }


def _raw_reply(value) -> str:
    """The raw reply text for audit, from a model object or a string."""
    if isinstance(value, str):
        return value
    content = getattr(value, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(value, BaseModel):
        value = value.model_dump()
        # Keep the opening ``original_reply`` byte-compatible: only emit the
        # ``responses`` field when it actually carries assignment answers.
        if isinstance(value, dict) and value.get("responses") == []:
            value = {k: v for k, v in value.items() if k != "responses"}
    try:
        return json.dumps(value, default=str)
    except (TypeError, ValueError):
        return str(value)


def _claims_from_model(value) -> list:
    """Pull a claims list from a structured result or raw text reply.

    Structured providers may hand back one ``OpeningClaim``, a claims envelope,
    a dict with a ``claims`` key, a bare list, or (text route) a JSON string.
    """
    if isinstance(value, OpeningClaim):
        return [value]
    if isinstance(value, _ClaimsEnvelope):
        return value.claims
    if isinstance(value, BaseModel) and hasattr(value, "claims"):
        return value.claims
    if isinstance(value, Mapping) and "claims" in value:
        return value["claims"]
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        parsed = _ClaimsEnvelope.model_validate(json.loads(value))
        return parsed.claims
    raise ValueError("unrecognised structured reply shape")


def _bind_claims_schema(llm, analyst: str, cross_round: int = 0):
    """Bind the claims schema, treating an auto-generated mock as unsupported.

    Test doubles that never configure ``with_structured_output`` expose it only
    as an auto-created mock child. That is not a real structured capability, so
    it must take the validated-text path; real clients (and doubles that
    explicitly configure the binding) return a concrete runnable bound object.

    The single ``_ClaimsEnvelope`` schema declares optional ``responses``, so a
    cross-round structured reply keeps its assignment responses through
    ``original_reply`` while openings (which omit them) are unchanged.
    """
    children = getattr(llm, "_mock_children", None)
    if isinstance(children, Mapping) and "with_structured_output" not in children:
        return None
    binder = getattr(llm, "with_structured_output", None)
    if binder is None:
        return None
    return bind_structured(llm, _ClaimsEnvelope, analyst)


def _validate_structured_drafts(drafts) -> None:
    """Raise if any structured draft fails the claim schema.

    A structured reply that violates the bound schema is a malformed reply, not
    a per-claim content rejection; the caller records it with the
    ``malformed_structured_reply`` reason and makes no second invocation.
    """
    if not isinstance(drafts, (list, tuple)):
        raise ValueError("structured reply is not a claim list")
    for item in drafts:
        if isinstance(item, OpeningClaim):
            OpeningClaim.model_validate(item.model_dump())
        else:
            OpeningClaim.model_validate(item)


def extract_opening_claims(
    llm,
    prompt,
    evidence_refs: Sequence[Mapping],
    *,
    analyst: str,
    supporting_reports: set[str] | None = None,
    known_reports: set[str] | None = None,
    reports: Mapping | None = None,
    trade_date: str | None = None,
    max_new_claims_per_turn: int = DEFAULT_MAX_NEW_CLAIMS_PER_TURN,
    max_claim_chars: int = DEFAULT_MAX_CLAIM_CHARS,
    cross_round: int = 0,
) -> dict:
    """Make exactly one model invocation and record the opening's claims.

    Native structured output when supported; otherwise one text call whose JSON
    reply is validated. A malformed structured reply becomes a rejection after
    that single call. Runtime exceptions propagate unchanged. ``reports`` is the
    original report map used to fact-check facts against their cited spans.
    ``max_new_claims_per_turn`` and ``max_claim_chars`` bound this turn's new
    claims (see :func:`parse_opening_claims`).
    """
    supporting = supporting_reports or set()
    known = known_reports or set()
    structured_llm = _bind_claims_schema(llm, analyst, cross_round=cross_round)

    def _parse(drafts):
        return parse_opening_claims(
            drafts,
            evidence_refs,
            analyst=analyst,
            supporting_reports=supporting,
            known_reports=known,
            reports=reports,
            trade_date=trade_date,
            max_new_claims_per_turn=max_new_claims_per_turn,
            max_claim_chars=max_claim_chars,
            cross_round=cross_round,
        )

    if structured_llm is not None:
        # Structured mode was chosen before invocation. From here on there is
        # exactly one model request: no text fallback, no retry. A provider
        # output that fails to parse (OutputParserException) is recorded as a
        # rejection using whatever raw reply it carries. Every other exception,
        # including timeout, connection errors and NotImplementedError raised by
        # invoke, propagates unchanged.
        mode = "structured"
        try:
            raw = structured_llm.invoke(prompt)
        except OutputParserException as exc:
            original = _raw_reply(exc.llm_output if exc.llm_output is not None else "")
            result = {
                "accepted": [],
                "discussion": [],
                "unique_evidence_ids": 0,
                "total_citations": 0,
                "rejected": [
                    {"index": None, "reason": "malformed_structured_reply",
                     "detail": type(exc).__name__}
                ],
            }
            return {
                "mode": mode,
                "schema_version": CLAIM_SCHEMA_VERSION,
                "analyst": analyst,
                "argument": _argument_text(analyst, original, result),
                "original_reply": original,
                "accepted": result["accepted"],
                "duplicates": result.get("duplicates", []),
                "discussion": result["discussion"],
                "unresolved": result.get("unresolved", []),
                "rejected": result["rejected"],
                "unique_evidence_ids": result.get("unique_evidence_ids", 0),
                "total_citations": result.get("total_citations", 0),
            }
        original = _raw_reply(raw)
        try:
            drafts = _claims_from_model(raw)
            _validate_structured_drafts(drafts)
            result = _parse(drafts)
        except (ValidationError, ValueError, json.JSONDecodeError, TypeError) as exc:
            result = {
                "accepted": [],
                "discussion": [],
                "unique_evidence_ids": 0,
                "total_citations": 0,
                "rejected": [
                    {"index": None, "reason": "malformed_structured_reply",
                     "detail": type(exc).__name__}
                ],
            }
        return {
            "mode": mode,
            "schema_version": CLAIM_SCHEMA_VERSION,
            "analyst": analyst,
            "argument": _argument_text(analyst, original, result),
            "original_reply": original,
            "accepted": result["accepted"],
            "duplicates": result.get("duplicates", []),
            "discussion": result["discussion"],
            "unresolved": result.get("unresolved", []),
            "rejected": result["rejected"],
            "unique_evidence_ids": result.get("unique_evidence_ids", 0),
            "total_citations": result.get("total_citations", 0),
        }

    mode = "text"
    # Native structured output was explicitly unsupported, so the text route is
    # selected here, before the single text call. This is the one actual switch
    # point; a later content failure is not another switch.
    record_fallback(
        component=analyst,
        operation="extract_opening_claims",
        from_target="structured",
        to_target="text",
        reason_category=ErrorCategory.STRUCTURED_UNSUPPORTED,
        guarantee_degraded=True,
    )
    instructions = (
        TEXT_CROSS_ROUND_INSTRUCTIONS if cross_round >= 1 else TEXT_CLAIMS_INSTRUCTIONS
    )
    text_prompt = (
        f"{prompt}\n\n{instructions}"
        if isinstance(prompt, str) else prompt
    )
    reply = llm.invoke(text_prompt)
    original = _raw_reply(reply)
    try:
        result = _parse(_claims_from_model(original))
    except (ValidationError, ValueError, json.JSONDecodeError, TypeError):
        result = {
            "accepted": [],
            "discussion": [],
            "unique_evidence_ids": 0,
            "total_citations": 0,
            "rejected": [
                {"index": None, "reason": "unparseable_text_reply"}
            ],
        }

    return {
        "mode": mode,
        "schema_version": CLAIM_SCHEMA_VERSION,
        "analyst": analyst,
        "argument": _argument_text(analyst, original, result),
        "original_reply": original,
        "accepted": result["accepted"],
        "duplicates": result.get("duplicates", []),
        "discussion": result["discussion"],
        "unresolved": result.get("unresolved", []),
        "rejected": result["rejected"],
        "unique_evidence_ids": result.get("unique_evidence_ids", 0),
        "total_citations": result.get("total_citations", 0),
    }


def _argument_text(analyst: str, original: str, result: Mapping) -> str:
    """The opening prose for the debate history.

    When the opening yields at least one accepted claim, the argument is the
    accepted claim text joined (plus discussion/unresolved material). Repeat
    claims live in ``duplicates`` (not ``accepted``), so each original claim is
    emitted exactly once and its repeats never appear here. When it yields **no
    accepted claims**, a neutral summary is emitted instead of the raw reply, so
    rejected text can never reach the Manager through the debate history. The raw
    reply is still kept in the audit record separately.
    """
    if not result["accepted"]:
        return _neutral_summary(analyst)
    texts = [c["text"] for c in result["accepted"]]
    texts += [c["text"] for c in result["discussion"]]
    texts += [c["text"] for c in result.get("unresolved", [])]
    return " ".join(texts)


_NEUTRAL_SUMMARIES = {
    "bull": (
        "The bull analyst opened without any claim that could be accepted as "
        "evidence this turn."
    ),
    "bear": (
        "The bear analyst opened without any claim that could be accepted as "
        "evidence this turn."
    ),
}


def _neutral_summary(analyst: str) -> str:
    """A neutral, non-evidential summary for an opening with no accepted claims."""
    return _NEUTRAL_SUMMARIES.get(
        analyst, "The opening produced no accepted evidence this turn."
    )


def record_opening_turn(
    llm,
    prompt,
    research_state: Mapping,
    reports: Mapping,
    quality,
    *,
    analyst: str,
    cross_round: int = 0,
) -> tuple[dict, dict]:
    """Extract claims for one enhanced turn and append the audit record.

    Handles both the opening (``cross_round=0``) and later cross turns
    (``cross_round>=1``). Returns ``(claim_record, updated_research_state)``.
    Citations are validated against the same ``evidence_refs`` the prompts
    display; the updated snapshot carries the record under ``claim_records`` for
    the manager step. Each turn makes exactly one logical model call through the
    shared schema/reference/fact/quality/budget checks. Claim ids are turn-aware:
    openings keep ``{analyst}-claim-NN`` and cross rounds use
    ``{analyst}-r<cross_round>-claim-NN``.
    """
    evidence_refs = research_state.get("evidence_refs", [])
    trade_date = _research_trade_date(research_state)
    symbol = _research_ticker(research_state)
    context = claims_report_context(reports, quality, symbol=symbol, trade_date=trade_date)
    max_new_claims_per_turn, max_claim_chars = claim_limits()
    record = extract_opening_claims(
        llm,
        prompt,
        evidence_refs,
        analyst=analyst,
        supporting_reports=context["supporting_reports"],
        known_reports=context["known_reports"],
        reports=reports,
        trade_date=trade_date,
        max_new_claims_per_turn=max_new_claims_per_turn,
        max_claim_chars=max_claim_chars,
        cross_round=cross_round,
    )
    updated = record_opening_claims(research_state, record)
    return record, updated


def _research_trade_date(research_state: Mapping) -> str | None:
    """The trade date recorded in the research snapshot, if any."""
    brief = research_state.get("shared_brief")
    if isinstance(brief, Mapping) and brief.get("trade_date"):
        return str(brief["trade_date"])
    if research_state.get("trade_date"):
        return str(research_state["trade_date"])
    return None


def _research_ticker(research_state: Mapping) -> str | None:
    """The ticker recorded in the research snapshot, if any."""
    brief = research_state.get("shared_brief")
    if isinstance(brief, Mapping) and brief.get("ticker"):
        return str(brief["ticker"])
    if research_state.get("ticker"):
        return str(research_state["ticker"])
    return None
