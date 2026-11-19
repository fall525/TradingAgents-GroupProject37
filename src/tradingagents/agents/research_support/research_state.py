"""S2-B-1 shared research brief for the serial Bull -> Bear researchers.

The Bull researcher builds one snapshot on its first turn, stores it whole in
``state["research_state"]``, and the Bear reads that same snapshot. Because the
two run serially, ``research_state`` uses LangGraph's default whole-value update
(no reducer).

The snapshot is deterministic and model-free:

- ``schema_version`` (initial ``"1"``), ``snapshot_id`` (a SHA-256 of the ticker,
  trade date and the original report contents in the canonical analyst order,
  so it stays the same across debate phases), ``phase`` and ``shared_brief``;
- ``evidence_refs``: one entry per eligible report, each naming its source
  report and a half-open ``[start, end)`` Python character span into the
  original report, with a deterministically selected literal excerpt and a
  per-excerpt ``date`` (explicitly ``None`` when unknown).

Eligibility: a report the shared evaluator classifies ``excluded`` or
``unverified`` (a report-level error, a missing report, or unreadable quality
metadata — read here from the original ``analyst_quality`` channel) is dropped.
The date rule is applied per source passage: a passage carrying an explicit date
after ``trade_date`` is filtered out *before* excerpt selection, so a past
passage in the same report (or the same excerpt window) survives. Unknown dates
are kept and recorded as ``None``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence

from tradingagents.agents.research_support.quality import evaluate_analyst_quality
from tradingagents.dataflows.config import get_config

CANONICAL_REPORTS = (
    ("market", "market_report"),
    ("sentiment", "sentiment_report"),
    ("news", "news_report"),
    ("fundamentals", "fundamentals_report"),
)

RESEARCH_SCHEMA_VERSION = "1"

# Enhanced research runs at least one complete Bull-and-Bear cross round after
# both openings, up to this configured cap. A round counts only after both its
# turns commit.
DEFAULT_MAX_CROSS_ROUNDS = 2
_MAX_CROSS_ROUNDS_KEY = "research_max_cross_rounds"


def _coerce_positive_int(value, name: str) -> int:
    """Coerce a config value to a positive int, raising ``ValueError`` otherwise."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive integer")
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def research_max_cross_rounds() -> int:
    """Read and validate the cross-round cap from the run configuration.

    Absent -> ``DEFAULT_MAX_CROSS_ROUNDS`` (2). A present-but-invalid value (bool,
    float, non-numeric string, zero or negative) raises ``ValueError``.
    """
    raw = get_config().get(_MAX_CROSS_ROUNDS_KEY, DEFAULT_MAX_CROSS_ROUNDS)
    return _coerce_positive_int(raw, _MAX_CROSS_ROUNDS_KEY)


# Each cross round assigns at most this many opposing claims to each side. The
# overflow and claims introduced later stay pending for a subsequent round.
DEFAULT_MAX_ASSIGNED_CLAIMS_PER_ROUND = 3
_MAX_ASSIGNED_KEY = "research_max_assigned_claims_per_round"


def research_max_assigned_claims_per_round() -> int:
    """Read and validate the per-round assignment budget from run configuration.

    Absent -> ``DEFAULT_MAX_ASSIGNED_CLAIMS_PER_ROUND`` (3). A present-but-invalid
    value raises ``ValueError`` (same rule as the cross-round cap).
    """
    raw = get_config().get(_MAX_ASSIGNED_KEY, DEFAULT_MAX_ASSIGNED_CLAIMS_PER_ROUND)
    return _coerce_positive_int(raw, _MAX_ASSIGNED_KEY)

# One leading literal excerpt per report keeps the brief compact and stable.
_EXCERPT_MIN_CHARS = 120
_EXCERPT_MAX_CHARS = 400
_DATE_RE = re.compile(r"\(\s*(\d{4})-(\d{2})-(\d{2})\s*\)")
_BOUNDARY_RE = re.compile(r"[.!?](?:\s|$)")
_FIELD_SEP = "\x1f"


def compute_snapshot_id(ticker: str, trade_date: str, reports: Mapping) -> str:
    """SHA-256 over ticker + trade date + original report contents (fixed order)."""
    parts = [str(ticker), str(trade_date)]
    for _analyst, report_key in CANONICAL_REPORTS:
        text = reports.get(report_key)
        parts.append(text if isinstance(text, str) else "")
    return hashlib.sha256(_FIELD_SEP.join(parts).encode()).hexdigest()


def _passage_spans(text: str) -> list[tuple[int, int]]:
    """Split ``text`` into half-open ``[start, end)`` passages.

    A passage ends at a sentence boundary or just before the next explicit date
    marker, so a marker starts a new passage even mid-sentence. That keeps the
    date on each passage local: a second ``(YYYY-MM-DD)`` in the same sentence
    cannot be made eligible by the first (past) marker.
    """
    cuts = [0]
    for match in _BOUNDARY_RE.finditer(text):
        cuts.append(match.end())
    for match in _DATE_RE.finditer(text):
        if match.start() > 0:
            cuts.append(match.start())
    cuts = sorted(set(cuts))
    spans = []
    for i, start in enumerate(cuts):
        end = cuts[i + 1] if i + 1 < len(cuts) else len(text)
        if end > start:
            spans.append((start, end))
    return spans


def _passage_date(passage: str) -> str | None:
    """The passage's explicit date (``YYYY-MM-DD``) from a marker, or None."""
    match = _DATE_RE.search(passage)
    if not match:
        return None
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def _future_spans(report: str, trade_date: str) -> list[tuple[int, int]]:
    """Half-open spans of passages explicitly dated after ``trade_date``."""
    spans = []
    if not isinstance(report, str) or not report:
        return spans
    for start, end in _passage_spans(report):
        date = _passage_date(report[start:end])
        if date is not None and date > str(trade_date):
            spans.append((start, end))
    return spans


def filter_future_passages(report: str, trade_date: str) -> str:
    """Return ``report`` with future-dated passages masked, length preserved.

    Each passage explicitly dated after ``trade_date`` is replaced by spaces of
    the same length, so every surviving character keeps its original index and
    the masked text cannot re-enter a prompt.
    """
    if not isinstance(report, str) or not report:
        return report
    chars = list(report)
    for start, end in _future_spans(report, trade_date):
        for i in range(start, end):
            if chars[i] != "\n":
                chars[i] = " "
    return "".join(chars)


def _eligible_reports(reports: Mapping, quality: Mapping, symbol=None, trade_date=None) -> set[str]:
    """Report keys whose report the shared evaluator treats as material.

    Only ``evidence`` and ``supporting`` decisions are eligible; ``excluded``
    and ``unverified`` are not supplied as material (REQ-FR-004, REQ-INV-007).
    Identity is checked when ``symbol``/``trade_date`` are supplied.
    """
    results = evaluate_analyst_quality(quality, reports, symbol=symbol, trade_date=trade_date)
    return {
        f"{entry['analyst']}_report"
        for entry in results
        if entry["decision"] in {"evidence", "supporting"}
    }


def _eligible_run(report: str, future_spans: list[tuple[int, int]]) -> tuple[int, int]:
    """The first stretch of non-whitespace text not covered by a filtered passage.

    Filtered passages are skipped in original-report coordinates, so an eligible
    span *after* an excluded passage (including one at the very start) is still
    found; whitespace-only gaps are skipped too. A run ends where the next
    future-dated passage begins, so an excerpt chosen inside it never straddles
    a filtered passage and its literal ``original[start:end]`` slice cannot
    contain the future text.
    """
    pos = 0
    for span_start, span_end in future_spans:
        found = _first_nonblank(report, pos, span_start)
        if found is not None:
            return found, span_start
        pos = max(pos, span_end)
    found = _first_nonblank(report, pos, len(report))
    if found is not None:
        return found, len(report)
    return 0, 0


def _first_nonblank(report: str, start: int, end: int) -> int | None:
    """Index of the first non-whitespace character in ``[start, end)``, or None."""
    for i in range(start, end):
        if not report[i].isspace():
            return i
    return None


def _select_excerpt(
    report: str, run_start: int, run_end: int
) -> tuple[int, int, str]:
    """Deterministically pick a literal excerpt from an eligible run.

    ``report`` is the original. The span is half-open ``[start, end)`` into the
    original and ``excerpt`` is its literal slice (no character fabricated).
    Whole sentences are preferred up to ``_EXCERPT_MIN_CHARS``.
    """
    if run_end <= run_start:
        return 0, 0, ""
    run = report[run_start:run_end]
    end = 0
    for match in _BOUNDARY_RE.finditer(run):
        end = run_start + match.end()
        if end - run_start >= _EXCERPT_MIN_CHARS:
            break
    if end == 0 or end - run_start < _EXCERPT_MIN_CHARS:
        end = min(run_end, run_start + _EXCERPT_MIN_CHARS)
    end = min(end, run_start + _EXCERPT_MAX_CHARS, run_end)
    excerpt = report[run_start:end].rstrip()
    return run_start, run_start + len(excerpt), excerpt


def _excerpt_date(report: str, start: int, end: int) -> str | None:
    """The explicit date of the excerpt's first passage, or None when unknown."""
    if start >= end:
        return None
    first_passage_end = end
    for boundary in _BOUNDARY_RE.finditer(report, start, end):
        first_passage_end = boundary.end()
        break
    return _passage_date(report[start:first_passage_end])


def build_evidence_refs(
    reports: Mapping, quality: Mapping, trade_date: str, symbol=None
) -> list[dict]:
    """Deterministic, quality- and passage-date-filtered evidence references.

    The date rule runs per passage before excerpt selection: future-dated
    passages are masked out so they can never enter an excerpt, while a past
    passage in the same report or window is kept. Spans index the original
    report and ``excerpt`` is its literal slice. When ``symbol`` is supplied the
    envelope identity (symbol, trade date, report copy, schema, analyst) is
    checked before a report becomes eligible evidence.
    """
    identity_symbol = symbol
    identity_date = trade_date if symbol is not None else None
    eligible = _eligible_reports(reports, quality, symbol=identity_symbol,
                                 trade_date=identity_date)
    results = evaluate_analyst_quality(
        quality, reports, symbol=identity_symbol, trade_date=identity_date
    )
    supporting = {
        f"{entry['analyst']}_report"
        for entry in results
        if entry["decision"] == "supporting"
    }
    refs = []
    for _analyst, report_key in CANONICAL_REPORTS:
        if report_key not in eligible:
            continue
        original = reports.get(report_key)
        if not isinstance(original, str):
            continue
        future_spans = _future_spans(original, trade_date)
        run_start, run_end = _eligible_run(original, future_spans)
        start, end, excerpt = _select_excerpt(original, run_start, run_end)
        if not excerpt.strip():
            continue
        date = _excerpt_date(original, start, end)
        refs.append(
            {
                "id": f"{report_key}:{start}-{end}",
                "report": report_key,
                "char_span": [start, end],
                "excerpt": excerpt,
                "date": date,
                "supporting": report_key in supporting,
            }
        )
    return refs


def report_material_text(report: str, trade_date: str) -> str:
    """The report with future-dated passages masked out, length preserved.

    The researchers use this for their report sections, so a filtered passage
    can never re-enter through the report text even if the shared brief omits it.
    """
    return filter_future_passages(report, trade_date)



def render_shared_brief(brief: Mapping) -> str:
    """Render the brief block embedded identically in both researcher prompts."""
    refs = brief.get("evidence_refs", [])
    lines = [
        "Shared research brief",
        f"ticker: {brief.get('ticker')} | trade date: {brief.get('trade_date')}",
        "",
    ]
    if not refs:
        lines.append("(no eligible evidence references for this run)")
    for ref in refs:
        date = ref["date"] if ref["date"] is not None else "unknown"
        lines.append(
            f"- [{ref['report']}] id={ref['id']} chars "
            f"[{ref['char_span'][0]}, {ref['char_span'][1]}) "
            f"date={date}: {ref['excerpt']}"
        )
    return "\n".join(lines)


def _evidence_excerpts(research_state: Mapping, evidence_ids) -> list[tuple[str, str]]:
    """The ``(id, excerpt)`` pairs for a claim's cited evidence ids, in cited order.

    Deterministic and model-free: ids are resolved against the shared brief's
    ``evidence_refs``; an id absent from the brief contributes nothing. Each pair
    keeps the cited id beside its excerpt so the linkage is explicit.
    """
    refs = research_state.get("evidence_refs") or []
    by_id = {
        str(ref["id"]): ref.get("excerpt", "")
        for ref in refs
        if isinstance(ref, Mapping) and ref.get("id")
    }
    pairs = []
    for cid in evidence_ids or []:
        excerpt = by_id.get(str(cid))
        if excerpt:
            pairs.append((str(cid), excerpt))
    return pairs


def _claims_index(research_state: Mapping) -> dict[str, Mapping]:
    """Every assignable claim (accepted/unresolved) keyed by id, with its analyst."""
    index = {}
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping):
            continue
        analyst = record.get("analyst")
        for bucket in ("accepted", "unresolved"):
            for claim in record.get(bucket, []):
                if isinstance(claim, Mapping) and claim.get("id"):
                    index[claim["id"]] = {**claim, "analyst": analyst}
    return index


def _claim_line(claim: Mapping, research_state: Mapping) -> str:
    """One deterministic claim line with its cited ``id`` -> excerpt pairs."""
    parts = [f"- {claim.get('id')} [{claim.get('priority', 'medium')}]: {claim.get('text', '')}"]
    for cid, excerpt in _evidence_excerpts(research_state, claim.get("evidence_ids")):
        parts.append(f'    excerpt id={cid} -> "{excerpt}"')
    return "\n".join(parts)


def summary_of_accepted_claims(research_state: Mapping, analyst: str) -> str:
    """A deterministic summary of one researcher's own *accepted* claims only.

    Lists the researcher's accepted claims in discovery order with each claim's
    cited ``id`` -> excerpt pairs. Unresolved claims stay in state/assignments but
    are not labelled accepted here. Built purely from ``claim_records`` and the
    shared brief (no model call). Returns "" when the researcher has none.
    """
    lines = []
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") != analyst:
            continue
        for claim in record.get("accepted", []):
            if isinstance(claim, Mapping) and claim.get("id") and claim.get("text"):
                lines.append(_claim_line(claim, research_state))
    if not lines:
        return ""
    return "Your accepted claims:\n" + "\n".join(lines)


def newly_accepted_opposing_claims(research_state: Mapping, analyst: str) -> str:
    """The opponent's most recently *accepted* claims, with cited excerpts.

    Uses the opponent's latest claim record's ``accepted`` bucket only, so
    newly accepted opposing claims are shown and unresolved ones are not
    mislabelled accepted. Deterministic and model-free. Returns "" when none.
    """
    opponent = "bear" if analyst == "bull" else "bull"
    latest = None
    for record in research_state.get("claim_records", []):
        if isinstance(record, Mapping) and record.get("analyst") == opponent:
            latest = record
    if latest is None:
        return ""
    lines = []
    for claim in latest.get("accepted", []):
        if isinstance(claim, Mapping) and claim.get("id") and claim.get("text"):
            lines.append(_claim_line(claim, research_state))
    if not lines:
        return ""
    return "Newly accepted opposing claims:\n" + "\n".join(lines)


def render_assignment_block(research_state: Mapping, round_index: int, analyst: str) -> str:
    """Render the frozen assigned-claim block for one side's cross-turn prompt.

    Lists each assigned opposing claim id (with its text and cited ``id`` ->
    excerpt pairs) using a stable ``target-id=<id>`` marker, and states the
    one-response-per-id contract. Absent or empty assignments render an empty
    string so the opening prompt is unchanged.
    """
    assignments = research_state.get("assignments") or {}
    frozen = assignments.get(int(round_index)) or {}
    assigned = list(frozen.get(analyst, [])) if isinstance(frozen, Mapping) else []
    if not assigned:
        return ""
    index = _claims_index(research_state)
    lines = [
        "Assigned opposing claims",
        "Respond to each assigned claim id below with exactly one stance: "
        "agree, oppose, or unresolved.",
    ]
    for cid in assigned:
        claim = index.get(cid)
        if claim is None:
            lines.append(f"- target-id={cid}: (unknown claim)")
            continue
        lines.append(f"- target-id={cid}: {claim.get('text', '')}")
        for ev_id, excerpt in _evidence_excerpts(research_state, claim.get("evidence_ids")):
            lines.append(f'    excerpt id={ev_id} -> "{excerpt}"')
    return "\n".join(lines)


def render_cross_turn_prompt(
    research_state: Mapping, analyst: str, round_index: int, quality_block: str = ""
) -> str:
    """Compose a cross-turn prompt block deterministically from ``research_state``.

    Sections (each omitted when empty), in order: the researcher's own accepted
    claims (with cited id -> excerpt pairs), the opponent's newly accepted claims,
    the frozen response assignments, and the relevant quality limits. The whole
    shared brief is deliberately NOT included: only excerpts linked by displayed
    claims' ``evidence_ids`` appear. No full debate history and no rejected reply
    text are included; both remain in ``research_state`` for audit. Built with no
    model call.
    """
    sections = []
    for section in (
        summary_of_accepted_claims(research_state, analyst),
        newly_accepted_opposing_claims(research_state, analyst),
        render_assignment_block(research_state, round_index, analyst),
    ):
        if section:
            sections.append(section)
    if quality_block:
        sections.append(quality_block)
    sections.append(
        "Cross-round guidance: rely only on your accepted claims, the assigned "
        "opposing claims and the excerpts above. Provide one "
        "agree/oppose/unresolved response per assigned target id."
    )
    return "\n\n".join(sections)


def _stored_refs(research_state: Mapping) -> list:
    """The stored evidence references, requiring the two copies to agree.

    The brief keeps one copy at the top level and one under ``shared_brief``;
    a divergent pair means the snapshot was tampered with or partially written,
    so it is rejected before either copy is trusted.
    """
    top = research_state.get("evidence_refs")
    shared = research_state.get("shared_brief")
    shared_refs = shared.get("evidence_refs") if isinstance(shared, Mapping) else None
    if not isinstance(top, list) or not isinstance(shared_refs, list):
        raise ValueError("Research brief evidence references are missing or malformed")
    if top != shared_refs:
        raise ValueError("Research brief evidence references disagree between copies")
    return top


def validate_research_state(state: Mapping, research_state: Mapping) -> Mapping:
    """Re-verify a reused research snapshot against the live run state (S2-B-1).

    A stored ``research_state`` may be handed back on reuse (for example a
    checkpoint resume). Before the brief is used or a model is called, this
    checks its ticker, trade date and report snapshot against the current state
    and confirms every stored evidence reference is still eligible under the
    current ``analyst_quality``. An incompatible snapshot raises ``ValueError``
    through the Stage 2 state-contract error path.

    Reads ``analyst_quality`` (the original Stage 1 channel) read-only.
    """
    if not isinstance(research_state, Mapping):
        raise ValueError("Research brief state is incompatible: not a mapping")
    if research_state.get("schema_version") != RESEARCH_SCHEMA_VERSION:
        raise ValueError(
            "Research brief schema version is unsupported: "
            f"expected {RESEARCH_SCHEMA_VERSION!r}, "
            f"found {research_state.get('schema_version')!r}"
        )
    ticker = str(state.get("company_of_interest", ""))
    trade_date = str(state.get("trade_date", ""))
    shared = research_state.get("shared_brief")
    if not isinstance(shared, Mapping):
        raise ValueError("Research brief state is incompatible: missing shared brief")
    if str(shared.get("ticker")) != ticker:
        raise ValueError(
            f"Research brief ticker changed: expected {ticker!r}, "
            f"found {shared.get('ticker')!r}"
        )
    if str(shared.get("trade_date")) != trade_date:
        raise ValueError(
            f"Research brief date changed: expected {trade_date!r}, "
            f"found {shared.get('trade_date')!r}"
        )
    reports = {report_key: state.get(report_key, "") for _a, report_key in CANONICAL_REPORTS}
    if research_state.get("snapshot_id") != compute_snapshot_id(ticker, trade_date, reports):
        raise ValueError("Research brief snapshot changed: report contents no longer match")

    stored = _stored_refs(research_state)
    eligible = build_evidence_refs(
        reports, state.get("analyst_quality"), trade_date, symbol=ticker
    )
    eligible_by_id = {ref["id"]: ref for ref in eligible}
    for ref in stored:
        if not isinstance(ref, Mapping):
            raise ValueError("Research brief evidence reference is malformed")
        current = eligible_by_id.get(ref.get("id"))
        if current is None:
            raise ValueError(
                f"Research brief evidence reference is no longer eligible: {ref.get('id')!r}"
            )
        # Compare every saved field against the live reference. A report that
        # changed from ok to partial keeps its span/excerpt but flips the
        # ``supporting`` flag (and may shift its ``date``); that is an
        # incompatible reuse and must be rejected before the model is invoked.
        for field in ("report", "char_span", "excerpt", "date", "supporting"):
            if current.get(field) != ref.get(field):
                raise ValueError(
                    "Research brief evidence reference changed "
                    f"({field}) for {ref.get('id')!r}"
                )
    return research_state


def build_research_state(state: Mapping, phase: str = "opening") -> dict:
    """Build the full ``research_state`` snapshot from the run state.

    Reads ``analyst_quality`` (the original Stage 1 channel) read-only.
    """
    ticker = str(state.get("company_of_interest", ""))
    trade_date = str(state.get("trade_date", ""))
    reports = {report_key: state.get(report_key, "") for _a, report_key in CANONICAL_REPORTS}
    quality = state.get("analyst_quality")

    evidence_refs = build_evidence_refs(reports, quality, trade_date, symbol=ticker)
    brief = {
        "ticker": ticker,
        "trade_date": trade_date,
        "evidence_refs": evidence_refs,
    }
    return {
        "schema_version": RESEARCH_SCHEMA_VERSION,
        "snapshot_id": compute_snapshot_id(ticker, trade_date, reports),
        "phase": phase,
        "shared_brief": {**brief, "rendered": render_shared_brief(brief)},
        "evidence_refs": evidence_refs,
        "openings": [],
        "expected_actor": "bull",
        "cross_rounds": 0,
        "max_cross_rounds": research_max_cross_rounds(),
        "assignments": {},
        "assignment_responses": [],
        "pending_claims": [],
    }


def completed_cross_rounds(count: int) -> int:
    """Complete cross rounds after the two openings, from the committed turn count.

    Bull and Bear each open once (turns 1 and 2). Every further pair of committed
    turns is one complete cross round; a lone cross turn does not count.
    """
    if not isinstance(count, int) or count < 2:
        return 0
    return (count - 2) // 2


def next_expected_actor(count: int) -> str:
    """The actor expected to speak next, given the committed turn count."""
    return "bull" if isinstance(count, int) and count % 2 == 0 else "bear"


def record_turn(
    research_state: Mapping, analyst: str, count: int, max_cross_rounds: int
) -> dict:
    """Return a copy of ``research_state`` advanced past one committed turn.

    Records the opening once (S2-D-1), then tracks the completed cross rounds,
    the configured cap and the actor expected next. The input is never mutated.
    """
    updated = record_opening(research_state, analyst)
    return {
        **updated,
        "expected_actor": next_expected_actor(count),
        "cross_rounds": completed_cross_rounds(count),
        "max_cross_rounds": max_cross_rounds,
    }


_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_RESPONSE_STANCES = frozenset({"agree", "oppose", "unresolved"})


def _opposing_claim_ids(research_state: Mapping, side: str) -> list[str]:
    """The opponent's assignable claim ids, in stable priority then discovery order.

    ``side`` is the analyst being assigned; the opponent is the other researcher.
    Only ``accepted`` and ``unresolved`` claim entries are assignable. Ordering is
    priority (high -> medium -> low) then the order the claims were discovered.
    """
    opponent = "bear" if side == "bull" else "bull"
    ordered = []
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") != opponent:
            continue
        for bucket in ("accepted", "unresolved"):
            for claim in record.get(bucket, []):
                if isinstance(claim, Mapping) and claim.get("id"):
                    ordered.append(claim)
    indexed = list(enumerate(ordered))
    indexed.sort(key=lambda pair: (_PRIORITY_ORDER.get(pair[1].get("priority"), 99), pair[0]))
    return [claim["id"] for _index, claim in indexed]


def _answered_ids(research_state: Mapping) -> set[str]:
    """Claim ids that have received a valid agree/oppose/unresolved response."""
    answered = set()
    for entry in research_state.get("assignment_responses") or []:
        if isinstance(entry, Mapping):
            for response in entry.get("responses", []):
                if isinstance(response, Mapping) and response.get("target"):
                    answered.add(response["target"])
    return answered


def _all_assignable_ids(research_state: Mapping) -> set[str]:
    """Every accepted/unresolved claim id eligible for assignment (both sides)."""
    ids = set()
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping):
            continue
        for bucket in ("accepted", "unresolved"):
            for claim in record.get(bucket, []):
                if isinstance(claim, Mapping) and claim.get("id"):
                    ids.add(claim["id"])
    return ids


def _pending_ids(research_state: Mapping) -> list[str]:
    """Assignable claim ids not yet answered, sorted for deterministic output."""
    return sorted(_all_assignable_ids(research_state) - _answered_ids(research_state))


_RESEARCHERS = ("bull", "bear")


def _researcher_claims(research_state: Mapping, buckets: Sequence[str]) -> list[Mapping]:
    """A researcher's claims from ``buckets`` in record and bucket order.

    Only ``bull`` and ``bear`` records contribute; each kept claim is a mapping
    with a non-empty ``id``. Read-only, so the order is the stored order.
    """
    collected = []
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") not in _RESEARCHERS:
            continue
        for bucket in buckets:
            for claim in record.get(bucket, []):
                if isinstance(claim, Mapping) and claim.get("id"):
                    collected.append(claim)
    return collected


def _manager_pending_high_ids(research_state: Mapping) -> list[str]:
    """Pending high-priority researcher claim ids, in stable priority order.

    Pending ids come from ``pending_claims`` (or, when absent, the computed
    pending set). Only accepted/unresolved ``bull``/``bear`` claims whose
    priority is ``high`` are kept, so non-researcher records and lower-priority
    pending claims are excluded.
    """
    stored = research_state.get("pending_claims")
    pending = (
        set(stored) if isinstance(stored, (list, tuple))
        else set(_pending_ids(research_state))
    )
    high = [
        claim["id"]
        for claim in _researcher_claims(research_state, ("accepted", "unresolved"))
        if claim.get("priority") == "high" and claim["id"] in pending
    ]
    return list(dict.fromkeys(high))


def _valid_evidence_ids(research_state: Mapping) -> list[str]:
    """The brief's evidence ids, in stored order, deduplicated."""
    ids = []
    for ref in research_state.get("evidence_refs") or []:
        if isinstance(ref, Mapping) and ref.get("id"):
            ids.append(str(ref["id"]))
    return list(dict.fromkeys(ids))


def _manager_disposition_targets(research_state: Mapping) -> list[tuple[Mapping, str]]:
    """Every disposition-eligible high claim with its status, in requirement order.

    Mirrors ``manager_requirements.disposition_claim_ids``: the *accepted*
    high-priority claims then the *unresolved* high-priority claims, in record and
    bucket order for the bull and bear researchers. Read-only. Each item pairs the
    claim with ``"accepted"`` or ``"unresolved"`` so the renderer can label an
    unresolved claim as a disposition target only, never accepted evidence.
    """
    targets: list[tuple[Mapping, str]] = []
    for record in research_state.get("claim_records", []):
        if not isinstance(record, Mapping) or record.get("analyst") not in _RESEARCHERS:
            continue
        for status, bucket in (("accepted", "accepted"), ("unresolved", "unresolved")):
            for claim in record.get(bucket, []):
                if (
                    isinstance(claim, Mapping)
                    and claim.get("id")
                    and claim.get("priority") == "high"
                ):
                    targets.append((claim, status))
    return targets


def _render_required_dispositions(research_state: Mapping) -> str:
    """The deterministic required-disposition section, or "" when none apply.

    Lists each target's id, priority, status (accepted / unresolved) and claim
    text on its own line so the prompt contract names every required disposition
    target, not only the pending ones.
    """
    lines = []
    for claim, status in _manager_disposition_targets(research_state):
        priority = claim.get("priority", "medium")
        lines.append(
            f"- {claim['id']} [{priority}] status={status}: {claim.get('text', '')}"
        )
    if not lines:
        return ""
    return (
        "Required dispositions (give exactly one agree/oppose/unresolved "
        "disposition with a nonblank reason for each; unresolved claims below "
        "are disposition targets only, not accepted evidence):\n"
        + "\n".join(lines)
    )


def _manager_response_rows(research_state: Mapping) -> list[str]:
    """One ``round/analyst target -> stance`` line per recorded valid response.

    A response is rendered only when its target is an assignable researcher
    claim id (accepted/unresolved) and its stance is in ``{agree, oppose,
    unresolved}``; malformed, unknown-target and stance-less entries are skipped.
    Emitted in stored order, so output is deterministic.
    """
    known = _all_assignable_ids(research_state)
    rows = []
    for entry in research_state.get("assignment_responses") or []:
        if not isinstance(entry, Mapping):
            continue
        round_index = entry.get("round")
        analyst = entry.get("analyst")
        for response in entry.get("responses", []):
            if not isinstance(response, Mapping):
                continue
            target = response.get("target")
            stance = response.get("stance")
            if not isinstance(target, str) or not target:
                continue
            if target not in known or stance not in _RESPONSE_STANCES:
                continue
            rows.append(f"- round {round_index} {analyst}: {target} -> {stance}")
    return rows


def render_manager_evidence_block(research_state: Mapping, quality_block: str = "") -> str:
    """Deterministic, read-only evidence block for the enhanced Manager prompt.

    Built purely from ``research_state`` (and an optional pre-rendered
    ``quality_block``) with no model call. Sections, each omitted when empty:

    - accepted original claims (bull then bear) with their cited ``id`` ->
      excerpt pairs;
    - recorded agree/oppose/unresolved responses;
    - required dispositions: every disposition-eligible high claim (id, priority,
      status, text), including answered claims absent from ``pending_claims``;
    - pending high-priority claim ids;
    - the brief's valid evidence ids;
    - the existing Stage 1 quality limitations, passed in verbatim.

    Excludes rejected claims, duplicate claim bodies (the ``duplicates`` bucket),
    malformed/unknown responses, and any raw model reply. Nothing in
    ``research_state`` is mutated. Returns "" when no section applies.
    """
    if not isinstance(research_state, Mapping):
        return ""
    sections = []

    accepted = [
        _claim_line(claim, research_state)
        for claim in _researcher_claims(research_state, ("accepted",))
        if claim.get("text")
    ]
    if accepted:
        sections.append("Accepted original claims:\n" + "\n".join(accepted))

    rows = _manager_response_rows(research_state)
    if rows:
        sections.append("Recorded agree/oppose/unresolved responses:\n" + "\n".join(rows))

    required = _render_required_dispositions(research_state)
    if required:
        sections.append(required)

    pending_high = _manager_pending_high_ids(research_state)
    if pending_high:
        sections.append(
            "Pending high-priority claim ids:\n- " + "\n- ".join(pending_high)
        )

    valid_ids = _valid_evidence_ids(research_state)
    if valid_ids:
        sections.append("Valid evidence ids:\n- " + "\n- ".join(valid_ids))

    if quality_block:
        sections.append(quality_block)

    if not sections:
        return ""
    return "Manager evidence handoff\n\n" + "\n\n".join(sections)


def assign_cross_round(research_state: Mapping, round_index: int) -> dict:
    """Freeze each side's assigned opposing claim ids for one cross round.

    Each side is assigned the opponent's not-yet-answered accepted/unresolved
    claims, ordered by stable priority then discovery order and capped by the
    configured per-round budget. Assigned but unanswered claims, overflow and
    claims introduced later stay in ``pending_claims`` for a subsequent round.
    Re-freezing the same round is idempotent (its frozen list is reused). The
    input is never mutated.
    """
    budget = research_max_assigned_claims_per_round()
    assignments = {int(k): v for k, v in (research_state.get("assignments") or {}).items()}
    key = int(round_index)
    if key in assignments and isinstance(assignments[key], Mapping):
        return research_state

    answered = _answered_ids(research_state)
    frozen = {}
    for side in ("bull", "bear"):
        candidates = [cid for cid in _opposing_claim_ids(research_state, side)
                      if cid not in answered]
        frozen[side] = candidates[:budget]
    assignments[key] = frozen
    return {**research_state, "assignments": assignments,
            "pending_claims": _pending_ids({**research_state, "assignments": assignments})}


def parse_claim_responses(raw, assigned_ids: Sequence[str]) -> dict:
    """Parse one agree/oppose/unresolved response per assigned id.

    ``raw`` is the structured/text reply object (a mapping with a ``responses``
    list, or a JSON string). Each assigned id must receive exactly one response
    with a stance in ``{agree, oppose, unresolved}``. Returns:

    - ``responses``: the first valid response per assigned id, in assignment order;
    - ``missing``: assigned ids with no valid response;
    - ``duplicate``: assigned ids answered more than once (first kept);
    - ``invalid``: assigned ids answered with an unknown stance;
    - ``unknown``: responded targets that were not assigned this round.

    The stance is kept separate from any fact-check verdict.
    """
    assigned = [str(i) for i in assigned_ids]
    responses_in = _coerce_response_list(raw)
    seen: dict[str, dict] = {}
    duplicate: list[str] = []
    invalid: list[str] = []
    unknown: list[str] = []
    assigned_set = set(assigned)
    for item in responses_in:
        target = item.get("target") if isinstance(item, Mapping) else None
        stance = item.get("stance") if isinstance(item, Mapping) else None
        if not isinstance(target, str) or not target:
            continue
        if target not in assigned_set:
            unknown.append(target)
            continue
        if stance not in _RESPONSE_STANCES:
            invalid.append(target)
            continue
        if target in seen:
            duplicate.append(target)
            continue
        seen[target] = {"target": target, "stance": stance}
    responses = [seen[t] for t in assigned if t in seen]
    missing = [t for t in assigned if t not in seen]
    # Preserve first-seen order and uniqueness for the diagnostic lists.
    return {
        "responses": responses,
        "missing": missing,
        "duplicate": list(dict.fromkeys(duplicate)),
        "invalid": list(dict.fromkeys(invalid)),
        "unknown": list(dict.fromkeys(unknown)),
    }


def _coerce_response_list(raw) -> list:
    """The raw ``responses`` list from a mapping, JSON string, or list."""
    import json

    if isinstance(raw, Mapping):
        responses = raw.get("responses")
        return list(responses) if isinstance(responses, (list, tuple)) else []
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, Mapping) and isinstance(parsed.get("responses"), (list, tuple)):
            return list(parsed["responses"])
        return []
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return []


def record_assignment_response(
    research_state: Mapping, round_index: int, analyst: str, raw
) -> dict:
    """Record one side's responses to its frozen assignment for a round.

    The assigned ids are those frozen for ``analyst`` at ``round_index``. Responses
    are stored in ``assignment_responses`` with their stance only (never a
    fact-check verdict). Assigned ids that were answered leave ``pending_claims``;
    unanswered assigned ids stay pending. The input is never mutated.
    """
    key = int(round_index)
    assignments = research_state.get("assignments") or {}
    frozen = assignments.get(key) or {}
    assigned = list(frozen.get(analyst, [])) if isinstance(frozen, Mapping) else []
    parsed = parse_claim_responses(raw, assigned)
    entry = {
        "round": key,
        "analyst": analyst,
        "assigned": assigned,
        "responses": parsed["responses"],
        "missing": parsed["missing"],
        "duplicate": parsed["duplicate"],
        "invalid": parsed["invalid"],
        "unknown": parsed["unknown"],
    }
    responses = list(research_state.get("assignment_responses") or [])
    responses.append(entry)
    updated = {**research_state, "assignment_responses": responses}
    updated["pending_claims"] = _pending_ids(updated)
    return updated


def record_opening(research_state: Mapping, analyst: str, phase: str = "opening") -> dict:
    """Return a copy of ``research_state`` recording ``analyst``'s opening once.

    ``openings`` records each researcher's completed opening turn exactly once
    (bull first, then bear). A second call for an analyst already recorded is a
    no-op, so a multi-round debate cannot duplicate the opening record (S2-D-1).
    The input mapping is never mutated.
    """
    openings = list(research_state.get("openings", []))
    if not has_opening(research_state, analyst):
        openings.append({"analyst": analyst, "phase": phase})
    return {**research_state, "openings": openings}


def has_opening(research_state: Mapping, analyst: str) -> bool:
    """Whether ``analyst`` has already completed an opening in ``research_state``."""
    return any(
        isinstance(entry, Mapping) and entry.get("analyst") == analyst
        for entry in research_state.get("openings", [])
    )


def record_opening_claims(
    research_state: Mapping, record: Mapping, phase: str = "opening"
) -> dict:
    """Return a copy of ``research_state`` with one claim record appended.

    One record is stored per enhanced opening under ``claim_records``; the
    analyst's raw reply and every accepted/rejected claim are kept for audit.
    The input mapping is never mutated.
    """
    records = list(research_state.get("claim_records", []))
    records.append({**dict(record), "phase": phase})
    return {**research_state, "claim_records": records}


def claims_report_context(reports: Mapping, quality, symbol=None, trade_date=None) -> dict:
    """Cite-validation context for opening claims (S2-S-1).

    Returns the set of every canonical report key (so a citation to a filtered
    report is ``ineligible``, not merely unknown) and the set of reports the
    shared evaluator marks ``supporting`` (partial), so a claim citing one is
    recorded ``supporting_only``. When ``symbol``/``trade_date`` are supplied the
    same identity check used for report material is applied, so a mismatched or
    unverifiable envelope's report is not treated as supporting evidence.
    """
    identity_date = trade_date if symbol is not None else None
    results = evaluate_analyst_quality(quality, reports, symbol=symbol, trade_date=identity_date)
    supporting = {
        f"{entry['analyst']}_report"
        for entry in results
        if entry["decision"] == "supporting"
    }
    return {
        "known_reports": {report_key for _a, report_key in CANONICAL_REPORTS},
        "supporting_reports": supporting,
    }
