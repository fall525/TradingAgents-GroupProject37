"""Shared Stage 2 quality evaluator for the Bull and Bear researchers.

Both researchers read ``state["analyst_quality"]`` through this one module so
their report material is filtered identically. The mapping is read-only: nothing
here mutates the envelopes or the state.

Decision per analyst, from Stage 1 ``status`` and ``findings[].severity``:

- ``unverified``: no envelope, or an unreadable/missing status. Absent quality
  metadata is ``unknown`` and the report is labelled unverified, never evidence.
- ``excluded``: the report is ``missing``/empty, or carries a report-level
  ``error`` finding (e.g. D-2 or D-4) even when ``status`` is ``ok``. Its text is
  dropped from the evidence supplied to either researcher.
- ``supporting``: ``status == "partial"``. The report is shown as supporting
  context with its source/coverage limits and an explicit note that it cannot
  support a direction on its own.
- ``evidence``: ``status == "ok"`` with no ``error`` finding.
"""

from __future__ import annotations

from collections.abc import Mapping

CANONICAL_ANALYSTS = ("market", "sentiment", "news", "fundamentals")

LABELS = {
    "market": "Market research report",
    "sentiment": "Social media sentiment report",
    "news": "Latest world affairs news",
    "fundamentals": "Company fundamentals report",
}

_PARTIAL_NOTE = (
    "supporting context only (a partial report: it cannot support a direction on its own; "
    "cite the source or coverage limits above if you rely on it)"
)
_UNVERIFIED_NOTE = (
    "unverified (quality metadata is absent or unreadable: treat this as unknown, "
    "not as evidence, and do not treat it as healthy)"
)
_EXCLUDED_NOTE = "excluded (not supplied as evidence)"


def _finding_severities(envelope) -> list[str]:
    """The severities of an envelope's findings, ignoring malformed entries."""
    raw = envelope.get("findings")
    if not isinstance(raw, list):
        return []
    severities = []
    for finding in raw:
        if isinstance(finding, Mapping) and isinstance(finding.get("severity"), str):
            severities.append(finding["severity"])
    return severities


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


def evaluate_analyst_report(envelope, report_text, analyst: str) -> dict:
    """Classify one analyst's report as evidence/supporting/excluded/unverified.

    Pure and read-only on ``envelope``.
    """
    text = report_text if isinstance(report_text, str) else ""
    has_text = bool(text.strip())

    if not isinstance(envelope, Mapping):
        return {"analyst": analyst, "decision": "unverified", "text": "", "limits": ""}

    status = envelope.get("status")
    if not isinstance(status, str) or status not in {"ok", "partial", "missing", "unknown"}:
        status = "unknown"

    limits = _coverage_limits(envelope)
    severities = _finding_severities(envelope)

    if status == "missing" or not has_text:
        return {"analyst": analyst, "decision": "excluded", "text": text, "limits": limits}
    if "error" in severities:
        return {"analyst": analyst, "decision": "excluded", "text": text, "limits": limits}
    if status == "partial":
        return {"analyst": analyst, "decision": "supporting", "text": text, "limits": limits}
    if status == "ok":
        return {"analyst": analyst, "decision": "evidence", "text": text, "limits": ""}
    return {"analyst": analyst, "decision": "unverified", "text": "", "limits": limits}


def evaluate_analyst_quality(quality, reports: Mapping) -> list[dict]:
    """Evaluate the four canonical analysts from ``analyst_quality`` and report texts."""
    quality = quality if isinstance(quality, Mapping) else {}
    results = []
    for analyst in CANONICAL_ANALYSTS:
        envelope = quality.get(analyst)
        report_text = ""
        if isinstance(reports, Mapping):
            report_text = reports.get(f"{analyst}_report", "")
        results.append(evaluate_analyst_report(envelope, report_text, analyst))
    return results


def render_report_material(results, fundamentals_label=None) -> dict:
    """Turn evaluated entries into the labelled report strings for one prompt.

    Only ``evidence`` and ``supporting`` reports contribute their text. ``excluded``
    and ``unverified`` reports never carry their text into the prompt; an
    unverified analyst is labelled as such. Returns a mapping keyed by analyst.
    """
    material = {}
    for entry in results:
        analyst = entry["analyst"]
        label = LABELS.get(analyst, analyst)
        if analyst == "fundamentals" and fundamentals_label:
            label = fundamentals_label
        decision = entry["decision"]
        text = entry.get("text", "")
        limits = entry.get("limits", "")
        if decision == "excluded":
            material[analyst] = f"{label}: {_EXCLUDED_NOTE}"
        elif decision == "unverified":
            material[analyst] = f"{label}: {_UNVERIFIED_NOTE}"
        elif decision == "supporting":
            detail = f" ({limits})" if limits else ""
            material[analyst] = f"{label}{detail}: {text} — {_PARTIAL_NOTE}"
        else:
            material[analyst] = f"{label}: {text}"
    return material
