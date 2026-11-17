"""S2-S-1 deterministic fact checker for opening claims.

This module verifies a claim against the *original* report spans its evidence
ids point to. It is model-free and independent of Stage 1 quality: the verdict
it returns (``report_consistent`` / ``source_linked`` / ``conflict`` /
``unverifiable``) is a separate field on the opening claim record, never folded
into ``analyst_quality``.

Scope for this step: clearly identified RSI and closing-price facts are checked
first, using explicit value / unit / date / context rules. Any claim that does
not match a supported fact pattern is ``unverifiable`` rather than guessed at.

Verdicts:

- ``report_consistent``: a recognized fact whose value, unit, date and context
  all agree with the cited report span.
- ``source_linked``: an opinion (or non-valued statement) that cites at least
  one resolvable span, without asserting a checkable value.
- ``conflict``: a recognized fact that contradicts the cited span (wrong value,
  wrong unit, mismatched date, or wrong metric context).
- ``unverifiable``: a fact that cannot be checked against its span (no supported
  pattern, no candidate value, or an ambiguous reference).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

VERDICTS = ("report_consistent", "source_linked", "conflict", "unverifiable")

# A value carrying a percent sign is not a price; RSI is unitless 0..100.
_PCT = re.compile(r"%")
_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"

# RSI in a claim: "RSI at 58", "RSI 58", "RSI: 58", "RSI of 58".
_CLAIM_RSI = re.compile(
    rf"\brsi\b[^\d]{{0,12}}{_NUMBER}", re.IGNORECASE
)
# RSI in a report span, the same shape.
_SPAN_RSI = re.compile(rf"\brsi\b[^\d]{{0,12}}{_NUMBER}", re.IGNORECASE)

# Closing price in a claim: "closed at 100.5", "closing price of 100.5",
# "last close 100.5", "close of 100.5".
_CLAIM_PRICE = re.compile(
    rf"(?:closed at|closing price|last close|close of)\s*[:$]?\s*[$€£¥]?\s*{_NUMBER}",
    re.IGNORECASE,
)
_SPAN_PRICE = re.compile(
    rf"(?:closed at|closing price|last close|close of)\s*[:$]?\s*[$€£¥]?\s*{_NUMBER}",
    re.IGNORECASE,
)

_CLAIM_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

# Relative tolerance for numeric agreement between a claim and its span.
_VALUE_TOLERANCE = 0.01


def _to_float(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _percent_close(text: str, match: re.Match) -> bool:
    """Whether the number in ``match`` is immediately followed by a percent sign."""
    tail = text[match.end():match.end() + 2]
    return bool(_PCT.match(tail))


def resolve_evidence(ref: Mapping, reports: Mapping) -> dict | None:
    """Resolve one evidence ref to its original report span and context.

    ``ref`` carries ``report`` and ``char_span`` [start, end). The original
    report is sliced so the checker reads the real text, not the excerpt copy.
    The context is the enclosing paragraph (a wider window around the span) for
    date/context rules.
    """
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
    span_text = original[start:end]
    # Paragraph context: expand to the blank-line-delimited block around the span.
    para_start = original.rfind("\n\n", 0, start)
    para_start = 0 if para_start == -1 else para_start + 2
    para_end = original.find("\n\n", end)
    para_end = len(original) if para_end == -1 else para_end
    return {
        "report": report_key,
        "char_span": [start, end],
        "span_text": span_text,
        "context_text": original[para_start:para_end],
        "date": ref.get("date"),
    }


def _closest(values: Sequence[float], target: float) -> bool:
    return any(abs(v - target) <= abs(target) * _VALUE_TOLERANCE for v in values)


def _claim_date(text: str) -> str | None:
    match = _CLAIM_DATE.search(text)
    if not match:
        return None
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def _check_rsi(claim: str, resolved: Sequence[Mapping]) -> dict:
    match = _CLAIM_RSI.search(claim)
    value = _to_float(match.group(1))
    if value is None:
        return {"verdict": "unverifiable", "reason": "ambiguous_reference"}
    if not (0.0 <= value <= 100.0):
        return {"verdict": "conflict", "reason": "unit", "metric": "rsi"}
    if _percent_close(claim, match):
        return {"verdict": "conflict", "reason": "unit", "metric": "rsi"}
    span_values = []
    for item in resolved:
        if not re.search(r"\brsi\b", item["span_text"], re.IGNORECASE):
            continue
        for span_match in _SPAN_RSI.finditer(item["span_text"]):
            span_value = _to_float(span_match.group(1))
            if span_value is not None:
                span_values.append(span_value)
    if not span_values:
        # No RSI in the cited span: context does not support an RSI fact.
        return {"verdict": "unverifiable", "reason": "no_supported_span", "metric": "rsi"}
    if _closest(span_values, value):
        return {"verdict": "report_consistent", "metric": "rsi"}
    return {"verdict": "conflict", "reason": "value", "metric": "rsi"}


def _check_price(claim: str, resolved: Sequence[Mapping]) -> dict:
    match = _CLAIM_PRICE.search(claim)
    value = _to_float(match.group(1))
    if value is None:
        return {"verdict": "unverifiable", "reason": "ambiguous_reference"}
    if _percent_close(claim, match):
        return {"verdict": "conflict", "reason": "unit", "metric": "price"}
    span_values = []
    span_dates = set()
    for item in resolved:
        for span_match in _SPAN_PRICE.finditer(item["context_text"]):
            span_value = _to_float(span_match.group(1))
            if span_value is not None:
                span_values.append(span_value)
        if item.get("date"):
            span_dates.add(str(item["date"]))
    if not span_values:
        return {"verdict": "unverifiable", "reason": "no_supported_span", "metric": "price"}
    claim_date = _claim_date(claim)
    if claim_date and span_dates and claim_date not in span_dates:
        return {"verdict": "conflict", "reason": "date", "metric": "price"}
    if _closest(span_values, value):
        return {"verdict": "report_consistent", "metric": "price"}
    return {"verdict": "conflict", "reason": "value", "metric": "price"}


def check_fact(claim_text: str, resolved: Sequence[Mapping]) -> dict:
    """Check a fact claim against its resolved spans; return a verdict dict.

    Supported patterns are tried in order (RSI, then closing price). A claim
    that matches no supported pattern is ``unverifiable``; it is never guessed
    consistent. ``conflict`` means the claim contradicts its own cited span.
    """
    if not isinstance(claim_text, str) or not claim_text.strip():
        return {"verdict": "unverifiable", "reason": "empty"}
    if not resolved:
        return {"verdict": "unverifiable", "reason": "no_resolved_span"}
    if _CLAIM_RSI.search(claim_text):
        return _check_rsi(claim_text, resolved)
    if _CLAIM_PRICE.search(claim_text):
        return _check_price(claim_text, resolved)
    return {"verdict": "unverifiable", "reason": "no_supported_fact"}


def check_claim(
    claim_text: str, kind: str, resolved: Sequence[Mapping]
) -> dict:
    """Check one claim by kind: facts are value-checked; opinions are linked."""
    if kind == "opinion":
        if resolved:
            return {"verdict": "source_linked"}
        return {"verdict": "unverifiable", "reason": "no_resolved_span"}
    return check_fact(claim_text, resolved)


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
