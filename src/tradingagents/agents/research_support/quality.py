"""Shared Stage 2 quality evaluator for the Bull and Bear researchers.

Both researchers read ``state["analyst_quality"]`` through this one module so
their report material is filtered identically. The mapping is read-only: nothing
here mutates the envelopes or the state.

Decision per analyst, from Stage 1 ``status`` and ``findings[].severity``:

- ``unverified``: no envelope, an unreadable/missing status, or malformed
  findings on an otherwise-ok envelope. A CHECK-ERROR finding also means the
  checks did not finish. Absent or unreadable quality metadata is
  ``unknown`` and the report is labelled unverified, never evidence.
- ``excluded``: the report is ``missing``/empty, or carries a readable
  report-level ``error`` finding (e.g. D-2 or D-4) even when ``status`` is
  ``ok``. Its text is dropped from the evidence supplied to either researcher.
- ``supporting``: ``status == "partial"``. The report is shown as supporting
  context with its source/coverage limits and an explicit note that it cannot
  support a direction on its own.
- ``evidence``: ``status == "ok"`` with no ``error`` finding.
"""

from __future__ import annotations

from collections.abc import Mapping

CANONICAL_ANALYSTS = ("market", "sentiment", "news", "fundamentals")

_PARTIAL_NOTE = (
    "[quality: supporting context only — a partial report cannot support a "
    "direction on its own; cite the listed source/coverage limit if you rely on it]"
)
_UNVERIFIED_NOTE = (
    "[quality: unverified — quality metadata is absent or unreadable; treat this "
    "report as unknown, not as evidence, and not as healthy]"
)
_EXCLUDED_NOTE = (
    "[quality: excluded — this report is not supplied as directional evidence]"
)


_SEVERITIES = {"info", "warn", "error"}
SUPPORTED_SCHEMA_VERSION = "1.0"
_IDENTITY_FIELDS = ("schema_version", "analyst", "symbol", "trade_date", "report_md")


def _identity_verdict(envelope, analyst: str, report_text, symbol, trade_date) -> str:
    """Classify a readable envelope's identity against the live run state.

    Returns:

    - ``"ok"``: identity validation is not requested, or every checked field is
      a string that matches the live state;
    - ``"mismatch"``: a checked field is present but explicitly contradicts the
      live state (wrong schema/analyst/symbol/date/report copy) -> ``excluded``;
    - ``"missing"``: a required identity field is absent or not a string, so the
      envelope cannot be trusted -> ``unverified``.

    ``schema_version``, the canonical analyst name and the byte-equivalent
    ``report_md`` copy are always required when validation runs; ``symbol`` and
    ``trade_date`` are required only when the caller supplies them. If the
    caller supplies neither, validation is skipped for backward compatibility.
    """
    if symbol is None and trade_date is None:
        return "ok"
    expected = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "analyst": analyst,
        "report_md": report_text if isinstance(report_text, str) else "",
    }
    if symbol is not None:
        expected["symbol"] = symbol
    if trade_date is not None:
        expected["trade_date"] = trade_date
    missing = False
    mismatch = False
    for field in _IDENTITY_FIELDS:
        if field not in expected:
            continue
        value = envelope.get(field)
        if not isinstance(value, str):
            missing = True
            continue
        if value != expected[field]:
            mismatch = True
    if mismatch:
        return "mismatch"
    if missing:
        return "missing"
    return "ok"


def _finding_severities(envelope) -> tuple[bool, bool]:
    """Scan an envelope's findings for a readable error and for malformed entries.

    Returns ``(has_error, malformed)``:

    - ``has_error`` is true when any entry has a readable ``severity == "error"``,
      even if other entries are malformed (precedence: a readable error excludes
      the report regardless of order);
    - ``malformed`` is true when ``findings`` is not a list, or any entry is not a
      mapping with a string severity, or a severity is outside
      ``{info, warn, error}``.

    The caller excludes on ``has_error`` and, absent a readable error, treats
    ``malformed`` as unverified.
    """
    raw = envelope.get("findings")
    if not isinstance(raw, list):
        return False, True
    has_error = False
    malformed = False
    for finding in raw:
        if not isinstance(finding, Mapping):
            malformed = True
            continue
        severity = finding.get("severity")
        if not isinstance(severity, str):
            malformed = True
            continue
        if severity == "error":
            has_error = True
        elif severity not in _SEVERITIES:
            malformed = True
    return has_error, malformed


def _coverage_limits(envelope) -> str:
    """A compact 'source: outcome; ...' view of coverage, or '' when unreadable."""
    coverage = envelope.get("coverage")
    if not isinstance(coverage, Mapping):
        return ""
    sources = coverage.get("sources")
    if sources is None:
        sources = coverage.get("dimensions")
    if not isinstance(sources, Mapping):
        return ""
    parts = [f"{str(name)}: {str(outcome)}" for name, outcome in sources.items()]
    return "; ".join(parts)


def evaluate_analyst_report(
    envelope, report_text, analyst: str, *, symbol=None, trade_date=None
) -> dict:
    """Classify one analyst's report as evidence/supporting/excluded/unverified.

    Pure and read-only on ``envelope``. When ``symbol``/``trade_date`` are
    supplied, the envelope's identity (schema, analyst, symbol, date and the
    byte-equivalent ``report_md`` copy) is checked against the live state before
    the report is accepted as evidence.
    """
    text = report_text if isinstance(report_text, str) else ""
    has_text = bool(text.strip())

    if not isinstance(envelope, Mapping):
        return {"analyst": analyst, "decision": "unverified", "text": "", "limits": ""}

    status = envelope.get("status")
    if not isinstance(status, str) or status not in {"ok", "partial", "missing", "unknown"}:
        status = "unknown"

    limits = _coverage_limits(envelope)
    has_error, malformed = _finding_severities(envelope)
    identity = _identity_verdict(envelope, analyst, text, symbol, trade_date)

    if status == "missing" or not has_text:
        return {"analyst": analyst, "decision": "excluded", "text": text, "limits": limits}
    if has_error:
        # A readable error finding excludes the report, even alongside malformed
        # entries and even when status is ok. This keeps precedence over any
        # identity mismatch below.
        return {"analyst": analyst, "decision": "excluded", "text": text, "limits": limits}
    if identity == "mismatch":
        # An explicit schema/analyst/symbol/date/report-copy mismatch excludes
        # the report outright; its text is not supplied as evidence.
        return {"analyst": analyst, "decision": "excluded", "text": text, "limits": limits}
    if isinstance(envelope.get("findings"), list) and any(
        isinstance(finding, Mapping) and finding.get("id") == "CHECK-ERROR"
        for finding in envelope["findings"]
    ):
        return {"analyst": analyst, "decision": "unverified", "text": "", "limits": limits}
    if malformed:
        # No readable error, but unreadable findings cannot be trusted as healthy.
        return {"analyst": analyst, "decision": "unverified", "text": "", "limits": limits}
    if identity == "missing":
        # Required identity metadata is absent or not a string: the envelope
        # cannot be trusted as healthy evidence.
        return {"analyst": analyst, "decision": "unverified", "text": "", "limits": limits}
    if status == "partial":
        return {"analyst": analyst, "decision": "supporting", "text": text, "limits": limits}
    if status == "ok":
        return {"analyst": analyst, "decision": "evidence", "text": text, "limits": ""}
    return {"analyst": analyst, "decision": "unverified", "text": "", "limits": limits}


def evaluate_analyst_quality(quality, reports: Mapping, *, symbol=None, trade_date=None) -> list[dict]:
    """Evaluate the four canonical analysts from ``analyst_quality`` and report texts.

    When ``symbol``/``trade_date`` are supplied, each envelope's identity is
    checked against the live state before its report is accepted as evidence.
    """
    quality = quality if isinstance(quality, Mapping) else {}
    results = []
    for analyst in CANONICAL_ANALYSTS:
        envelope = quality.get(analyst)
        report_text = ""
        if isinstance(reports, Mapping):
            report_text = reports.get(f"{analyst}_report", "")
        results.append(
            evaluate_analyst_report(
                envelope, report_text, analyst, symbol=symbol, trade_date=trade_date
            )
        )
    return results


def render_report_material(results) -> dict:
    """Turn evaluated entries into report content plus a trailing annotation.

    The Bull/Bear prompt templates already supply each report's label
    (e.g. ``Market research report: {market_research_report}``), so this returns
    only the report content and any quality annotation, never the label. Only
    ``evidence`` and ``supporting`` reports contribute their text; ``excluded``
    and ``unverified`` reports never carry their text into the prompt.
    Returns a mapping keyed by analyst.
    """
    material = {}
    for entry in results:
        analyst = entry["analyst"]
        decision = entry["decision"]
        text = entry.get("text", "")
        limits = entry.get("limits", "")
        if decision == "excluded":
            material[analyst] = _EXCLUDED_NOTE
        elif decision == "unverified":
            material[analyst] = _UNVERIFIED_NOTE
        elif decision == "supporting":
            detail = f" ({limits})" if limits else ""
            material[analyst] = f"{text} {detail} {_PARTIAL_NOTE}".strip()
        else:
            material[analyst] = text
    return material
