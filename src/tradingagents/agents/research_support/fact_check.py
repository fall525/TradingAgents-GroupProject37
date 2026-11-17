"""S2-Q-1 deterministic fact checker for opening claims.

This module verifies a claim against the *exact* original report span its
evidence ids point to. It is model-free and independent of Stage 1 quality: the
verdict (``report_consistent`` / ``source_linked`` / ``conflict`` /
``unverifiable``) is a separate field on the opening claim record, never folded
into ``analyst_quality``.

Every supported fact (RSI, closing price) is parsed into an *observation* that
binds value, unit/currency and date together. Dates and currencies are bound to
each individual observation, not to the whole span: a span holding both a
historical and a future observation keeps the historical one and excludes the
future one. An observation's date is the date marker of the passage it sits in.

Rules:

- Observations dated after ``trade_date`` are excluded from matching.
- A claim that asserts a date after ``trade_date`` is rejected (``conflict``)
  even when the cited source is undated.
- A claim that asserts a date or currency the citation cannot establish is
  ``unverifiable`` (it is neither confirmed nor refuted).
- Units are validated on both the claim and the cited observation (RSI is
  unitless 0..100; a price is never a percentage).
- A mixed claim (a supported fact plus another factual assertion the checker
  cannot verify) is ``unverifiable`` unless a checked fact already conflicts.

Verdicts:

- ``report_consistent``: every supported fact in the claim matches one eligible
  span observation on value, unit/currency and date, with no unverifiable extra.
- ``source_linked``: an opinion citing a resolvable span, with no valued fact.
- ``conflict``: a supported fact contradicts the cited span, or the claim is
  explicitly future-dated.
- ``unverifiable``: a fact that cannot be checked reliably.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

VERDICTS = ("report_consistent", "source_linked", "conflict", "unverifiable")

_PCT = re.compile(r"%")
_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"
_CURRENCY_SYMBOLS = {"$": "$", "€": "€", "£": "£", "¥": "¥"}
_CURRENCY_CODE = re.compile(r"\b(USD|HKD|JPY|CNY|CAD|AUD|INR|GBP|EUR)\b", re.IGNORECASE)

# RSI: "RSI at 58", "RSI 58", "RSI: 58", "RSI of 58".
_RSI = re.compile(rf"\brsi\b[^\d]{{0,12}}{_NUMBER}", re.IGNORECASE)

# Closing price: "closed at 100.5", "closing price of 100.5", "last close 100.5".
_PRICE = re.compile(
    rf"(?:closed at|closing price|last close|close of)\s*[:]?\s*([$€£¥])?\s*{_NUMBER}",
    re.IGNORECASE,
)

_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_BOUNDARY = re.compile(r"[.!?](?:\s|$)")

_VALUE_TOLERANCE = 0.01


def _to_float(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _percent_close(text: str, end: int) -> bool:
    """Whether the number ending at ``end`` is followed by '%' (space allowed)."""
    return bool(re.match(r"\s*%", text[end:end + 4]))


_NEGATION = re.compile(
    r"\b(?:not|no|never|neither|nor|isn[' ]?t|wasn[' ]?t|aren[' ]?t|"
    r"weren[' ]?t|won[' ]?t|doesn[' ]?t|didn[' ]?t|cannot|can[' ]?t)\b",
    re.IGNORECASE,
)


def _is_negated(passage: str, value_end: int) -> bool:
    """Whether a value in ``passage`` sits in a negated clause.

    The clause is the text up to and including the value, back to the nearest
    clause boundary, so "RSI was not 58" (cue after the metric, before the
    value) is recognised as negated.
    """
    clause_start = 0
    for boundary in re.finditer(r"[.!?;,]|\b(?:and|but)\b", passage[:value_end]):
        clause_start = boundary.end()
    clause = passage[clause_start:value_end]
    return bool(_NEGATION.search(clause))


def _dates(text: str) -> list[str]:
    return [f"{m.group(1)}-{m.group(2)}-{m.group(3)}" for m in _DATE.finditer(text)]


def _passages(text: str) -> list[tuple[int, int]]:
    """Half-open [start, end) passages: split at sentence ends and date markers.

    Mirrors the research-brief passage rule so a date marker starts a new
    passage; this keeps each observation bound to the date of its own sentence.
    """
    cuts = [0]
    for match in _BOUNDARY.finditer(text):
        cuts.append(match.end())
    for match in _DATE.finditer(text):
        if match.start() > 0:
            cuts.append(match.start())
    cuts = sorted(set(cuts))
    spans = []
    for i, start in enumerate(cuts):
        end = cuts[i + 1] if i + 1 < len(cuts) else len(text)
        if end > start:
            spans.append((start, end))
    return spans


def _currency_of(text: str, symbol: str | None) -> str | None:
    if symbol:
        return _CURRENCY_SYMBOLS.get(symbol, symbol)
    code = _CURRENCY_CODE.search(text)
    return code.group(1).upper() if code else None


def _observations(text: str) -> list[dict]:
    """Supported facts in ``text``, each bound to its own explicit date.

    An observation is dated only by a marker it can be attributed to without
    ambiguity:

    - a marker inside the observation's own passage, or
    - a marker that *starts* the immediately following passage (the inline
      "on YYYY-MM-DD." form splits at the date, so the date introduces the next
      passage).

    If no such marker exists the observation is undated. If two candidate
    markers compete (the following passage and the observation's own passage
    both carry different dates, or two following markers are possible), the
    date is set to ``None`` and ``ambiguous_date`` is flagged so matching stays
    conservative.
    """
    passages = _passages(text)
    obs: list[dict] = []
    for index, (start, end) in enumerate(passages):
        passage = text[start:end]
        own_dates = _dates(passage)
        following_date = _leading_marker_date(text, passages, index)
        date, ambiguous = _attribute_date(own_dates, following_date)
        for match in _RSI.finditer(passage):
            value = _to_float(match.group(1))
            if value is None:
                continue
            obs.append(
                {
                    "metric": "rsi",
                    "value": value,
                    "currency": None,
                    "percent": _percent_close(passage, match.end()),
                    "negated": _is_negated(passage, match.end()),
                    "date": date,
                    "ambiguous_date": ambiguous,
                }
            )
        for match in _PRICE.finditer(passage):
            value = _to_float(match.group(2))
            if value is None:
                continue
            obs.append(
                {
                    "metric": "price",
                    "value": value,
                    "currency": _currency_of(passage, match.group(1)),
                    "percent": _percent_close(passage, match.end()),
                    "negated": _is_negated(passage, match.end()),
                    "date": date,
                    "ambiguous_date": ambiguous,
                }
            )
    return obs


def _leading_marker_date(
    text: str, passages: Sequence[tuple[int, int]], index: int
) -> str | None:
    """The date that introduces the passage after ``index``, or None.

    The passage splitter may isolate a leading "(" into its own slide, so skip
    forward over punctuation-only passages until a date marker is found; a
    word-bearing passage that is itself undated ends the look-ahead.
    """
    for nxt in range(index + 1, len(passages)):
        start, end = passages[nxt]
        head = text[start:end].lstrip().lstrip("(").lstrip()
        match = _DATE.match(head)
        if match:
            return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
        if re.search(r"[A-Za-z]{2,}", text[start:end]):
            return None
    return None


def _attribute_date(own_dates: Sequence[str], following_date: str | None) -> tuple[str | None, bool]:
    """Resolve one observation's date from its own and following markers.

    Returns ``(date, ambiguous)``. A single unambiguous candidate wins; a
    conflict between own and following dates, or several own dates, is
    ambiguous (``date=None``).
    """
    candidates = list(own_dates)
    if following_date is not None:
        candidates.append(following_date)
    unique = sorted(set(candidates))
    if not unique:
        return None, False
    if len(unique) == 1:
        return unique[0], False
    return None, True


def _span_observations(span_text: str) -> list[dict]:
    return _observations(span_text)


def _claim_observations(claim: str) -> list[dict]:
    """Supported facts a claim positively asserts, each bound to its date.

    A negated fact ("RSI was not 58") is not a positive assertion and is dropped,
    so it never matches. A single claim-level date is applied to a fact whose
    own passage is undated (and not already ambiguous); an observation whose own
    passage is dated keeps its own date.
    """
    claim_dates = set(_dates(claim))
    single = next(iter(claim_dates)) if len(claim_dates) == 1 else None
    obs = [o for o in _observations(claim) if not o.get("negated")]
    if single is not None:
        for item in obs:
            if item["date"] is None and not item.get("ambiguous_date"):
                item["date"] = single
    return obs


def _obs_units_ok(obs: Mapping) -> bool:
    """Units must be valid for the metric on either side of the comparison."""
    if obs["metric"] == "rsi":
        return not obs["percent"] and 0.0 <= obs["value"] <= 100.0
    # A price is never a percentage.
    return not obs["percent"]


def _values_close(a: float, b: float) -> bool:
    return abs(a - b) <= abs(b) * _VALUE_TOLERANCE


def _is_future(date: str | None, trade_date: str | None) -> bool:
    return bool(date and trade_date and str(date) > str(trade_date))


def _match_one(claim_obs: Mapping, span_obs: Sequence[Mapping], trade_date: str | None) -> str:
    """Classify one claim observation against eligible span observations.

    Conservative: a negated or ambiguously-dated source observation never
    confirms a claim. Returns ``consistent`` / ``conflict`` / ``unverifiable``.
    """
    if not _obs_units_ok(claim_obs):
        return "conflict"
    same = [s for s in span_obs if s["metric"] == claim_obs["metric"]]
    if not same:
        # The cited span has no observation of this metric at all.
        return "conflict"
    value_matches = [s for s in same if _values_close(s["value"], claim_obs["value"])]
    if not value_matches:
        return "conflict"
    # A match whose source is negated or has an ambiguous date cannot confirm it.
    usable = [
        s for s in value_matches
        if not s.get("negated") and not s.get("ambiguous_date")
    ]
    if not usable:
        return "unverifiable"
    # Currency: a claim-asserted currency must be established by a usable obs.
    if claim_obs["currency"]:
        if not any(s["currency"] for s in usable):
            return "unverifiable"
        if not any(s["currency"] == claim_obs["currency"] for s in usable):
            return "conflict"
    # Date: a claim-asserted date must be established by a usable obs.
    if claim_obs["date"]:
        dated = [s for s in usable if s.get("date")]
        if not dated:
            return "unverifiable"
        if not any(str(s["date"]) == str(claim_obs["date"]) for s in dated):
            return "conflict"
    # A usable, unit-valid observation is required to confirm.
    good = [
        s for s in usable
        if _obs_units_ok(s)
        and (not claim_obs["currency"] or s["currency"] == claim_obs["currency"])
        and (not claim_obs["date"] or str(s.get("date")) == str(claim_obs["date"]))
    ]
    if good:
        return "consistent"
    if any(not _obs_units_ok(s) for s in usable):
        return "conflict"
    return "unverifiable"


def resolve_evidence(ref: Mapping, reports: Mapping) -> dict | None:
    """Resolve one evidence ref to its exact original report span (no span date)."""
    report_key = ref.get("report")
    span = ref.get("char_span")
    if not isinstance(report_key, str) or not isinstance(span, (list, tuple)) or len(span) != 2:
        return None
    original = reports.get(report_key)
    if not isinstance(original, str):
        return None
    start, end = int(span[0]), int(span[1])
    if start < 0 or end > len(original) or start >= end:
        return None
    return {
        "report": report_key,
        "char_span": [start, end],
        "span_text": original[start:end],
    }


_CONJUNCTION = re.compile(r"\b(?:and|also|plus|but|while|whereas)\b|;|,\s*(?:and\s+)?", re.IGNORECASE)
# Words that are not themselves a factual assertion when left behind.
_FILLER = re.compile(
    r"\b(?:the|a|an|was|were|is|are|be|at|of|on|in|for|to|it|this|that|"
    r"stock|price|close|closed|closing|today|now|currently|stood|sits|"
    r"approximately|roughly|about|around|near|level|reading|value|"
    r"rsi|percent|pct)\b",
    re.IGNORECASE,
)


def _residual_fact_assertion(claim: str) -> bool:
    """Whether the claim asserts a factual clause the checker did not verify.

    Conservative: the recognized RSI/price fact(s) are removed, along with date
    markers and filler words. Any leftover number, or any leftover content in a
    *separate* clause joined by a conjunction, is an unverified factual
    assertion (e.g. "revenue fell", "margin improved 3 points").
    """
    stripped = claim
    for pattern in (_PRICE, _RSI):
        stripped = pattern.sub(" ", stripped)
    stripped = _DATE.sub(" ", stripped)
    # A leftover bare number is definitely an unverified fact.
    if re.search(r"\d", stripped):
        return True
    # Only an *extra* clause joined by a conjunction can be an unverified
    # assertion; the single clause holding the fact (with its subject) is fine.
    clauses = _CONJUNCTION.split(stripped)
    if len(clauses) < 2:
        return False
    for clause in clauses:
        remainder = _FILLER.sub(" ", clause)
        if re.search(r"[A-Za-z]{2,}", remainder):
            return True
    return False


def check_fact(claim_text: str, resolved: Sequence[Mapping], *, trade_date: str | None = None) -> dict:
    """Check every supported fact in a claim against its exact cited spans."""
    if not isinstance(claim_text, str) or not claim_text.strip():
        return {"verdict": "unverifiable", "reason": "empty"}
    if not resolved:
        return {"verdict": "unverifiable", "reason": "no_resolved_span"}

    claim_obs = _claim_observations(claim_text)
    if not claim_obs:
        return {"verdict": "unverifiable", "reason": "no_supported_fact"}

    # An explicitly future-dated claim is rejected even if the source is undated.
    claim_dates = [o["date"] for o in claim_obs if o.get("date")]
    if any(_is_future(d, trade_date) for d in claim_dates):
        return {"verdict": "conflict", "reason": "future_date"}

    # A claim whose own date cannot be pinned to one observation (e.g. two
    # competing markers) must not match evidence or count as consistent, even
    # when its numeric value matches. It stays unverifiable and out of accepted.
    if any(o.get("ambiguous_date") for o in claim_obs):
        return {"verdict": "unverifiable", "reason": "ambiguous_date"}

    # Gather every span observation; future-dated ones are kept for reason
    # reporting but excluded from matching.
    all_span_obs: list[dict] = []
    for item in resolved:
        all_span_obs.extend(_span_observations(item["span_text"]))
    span_obs = [o for o in all_span_obs if not _is_future(o.get("date"), trade_date)]
    if not span_obs:
        return {"verdict": "unverifiable", "reason": "no_supported_span"}

    outcomes = [_match_one(cob, span_obs, trade_date) for cob in claim_obs]
    if any(o == "conflict" for o in outcomes):
        conflict_obs = claim_obs[outcomes.index("conflict")]
        return {
            "verdict": "conflict",
            "reason": _conflict_reason(conflict_obs, all_span_obs, trade_date),
            "metric": conflict_obs["metric"],
        }

    # Every recognized fact must be verifiable; a mixed claim with an extra
    # unverifiable factual assertion is itself unverifiable.
    mixed = _residual_fact_assertion(claim_text)
    if mixed or any(o == "unverifiable" for o in outcomes):
        return {"verdict": "unverifiable"}

    result = {"verdict": "report_consistent", "facts": len(claim_obs)}
    if len(claim_obs) == 1:
        result["metric"] = claim_obs[0]["metric"]
    return result


def _conflict_reason(
    claim_obs: Mapping, span_obs: Sequence[Mapping], trade_date: str | None = None
) -> str:
    metric = claim_obs["metric"]
    same = [s for s in span_obs if s["metric"] == metric]
    if not _obs_units_ok(claim_obs):
        return "unit"
    # A same-value observation that only exists after trade_date is a date issue.
    if any(
        _is_future(s.get("date"), trade_date) and _values_close(s["value"], claim_obs["value"])
        for s in same
    ):
        return "future_date"
    if claim_obs["currency"] and any(
        s["currency"] and s["currency"] != claim_obs["currency"] for s in same
    ):
        return "currency"
    if claim_obs["date"] and any(_values_close(s["value"], claim_obs["value"]) for s in same):
        return "date"
    if any(not _obs_units_ok(s) and _values_close(s["value"], claim_obs["value"]) for s in same):
        return "unit"
    if not same:
        return "context"
    return "value"


def check_claim(
    claim_text: str, kind: str, resolved: Sequence[Mapping], *, trade_date: str | None = None
) -> dict:
    """Check one claim by kind: facts are value-checked; opinions are linked."""
    if kind == "opinion":
        if resolved:
            return {"verdict": "source_linked"}
        return {"verdict": "unverifiable", "reason": "no_resolved_span"}
    return check_fact(claim_text, resolved, trade_date=trade_date)


def resolve_claim_refs(evidence_ids, evidence_refs: Sequence[Mapping], reports: Mapping) -> list[dict]:
    """Resolve a claim's evidence ids to original spans via the brief refs."""
    by_id = {
        str(ref["id"]): ref
        for ref in evidence_refs
        if isinstance(ref, Mapping) and ref.get("id")
    }
    resolved = []
    for cid in evidence_ids or []:
        ref = by_id.get(cid)
        if ref is None:
            continue
        item = resolve_evidence(ref, reports)
        if item is not None:
            resolved.append(item)
    return resolved
