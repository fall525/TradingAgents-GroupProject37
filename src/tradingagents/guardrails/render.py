"""Quality summary rendering (REQ-FR-007 E-2, REQ-INV-004, REQ-INV-007, REQ-INV-008).

``render_quality_summary`` turns the analyst envelopes in ``state`` into a small
markdown advisory block for downstream prompts. It is deterministic and safe:

- it returns ``""`` when every analyst is ``ok`` with no ``>= warn`` finding,
  and whenever there is no usable quality data (REQ-INV-004);
- it never embeds ``report_md`` — the block carries only status and flags;
- a ``status=missing``/``unknown`` row stays visible as ``missing``/``unknown``
  and is never shown as ``ok``, so an absent block or a missing row is never
  read as health (REQ-INV-007);
- each row's status equals its envelope status and each flag maps to a
  ``>= warn`` finding (REQ-INV-008).
"""

import os
from collections.abc import Mapping

from tradingagents.guardrails import config

ANALYSTS = ("market", "sentiment", "news", "fundamentals")

_SEVERITY_ORDER = {"info": 0, "warn": 1, "error": 2}
_SUMMARY_BYTE_LIMIT = 300

_RULES = (
    "RULES:",
    "UNKNOWN/missing:no evidence",
    "partial:low weight,cite provenance",
    "error=missing",
    "Say data relied on",
    "Absent:not health",
)


def _min_severity() -> str:
    """Injection floor from GUARDRAILS_MIN_SEVERITY_TO_INJECT (default warn)."""
    value = os.environ.get("GUARDRAILS_MIN_SEVERITY_TO_INJECT", "warn").strip().lower()
    return value if value in _SEVERITY_ORDER else "warn"


def _envelope_view(envelope):
    """A defensive (status, findings) view of one envelope or None if unusable."""
    if not isinstance(envelope, Mapping):
        return None
    status = envelope.get("status")
    if not isinstance(status, str) or status not in {"ok", "partial", "missing", "unknown"}:
        status = "unknown"
    raw_findings = envelope.get("findings")
    findings = []
    if isinstance(raw_findings, list):
        for finding in raw_findings:
            if not isinstance(finding, Mapping):
                continue
            severity = finding.get("severity")
            if severity in _SEVERITY_ORDER:
                findings.append(finding)
    return status, findings


def _flags(findings, floor: int) -> list[str]:
    """Findings at or above the injection floor, as '<id>: <message>' flags."""
    seen = []
    for finding in findings:
        if _SEVERITY_ORDER[finding["severity"]] < floor:
            continue
        rule_id = " ".join(str(finding.get("id", "")).split()) or "issue"
        message = " ".join(str(finding.get("message", "")).split())
        flag = f"{rule_id}: {message}" if message else rule_id
        flag = flag[:80].replace("|", r"\|")
        if flag not in seen:
            seen.append(flag)
    return seen


def _block(rows, *, counts=False):
    lines = ["## Data Quality Summary", "", "| Analyst | Status | Flags |", "|---|---|---|"]
    for analyst, status, flags in rows:
        if not flags:
            text = "—"
        elif counts:
            text = f"{len(flags)} flag" if len(flags) == 1 else f"{min(len(flags), 9)}{'+' if len(flags) > 9 else ''} flags"
        else:
            text = "; ".join(flags)
        lines.append(f"|{analyst}|{status}|{text}|")
    lines.extend(("", *_RULES))
    return "\n".join(lines)


def render_quality_summary(state=None) -> str:
    """Render a markdown quality summary, or "" when nothing needs flagging (REQ-FR-007).

    Never raises for any input (REQ-INV-004).
    """
    try:
        if not config.enabled():  # REQ-FR-010: disabled layer is fully inert
            return ""
        quality = None
        if isinstance(state, Mapping):
            quality = state.get("analyst_quality")
            if quality is None:
                # Design 3.1: a direct {analyst: envelope} mapping is quality data.
                quality = state
        if not isinstance(quality, Mapping) or not quality:
            return ""

        floor = _SEVERITY_ORDER[_min_severity()]

        rows = []
        any_issue = False
        for analyst in ANALYSTS:
            view = _envelope_view(quality.get(analyst))
            if view is None:
                continue
            status, findings = view
            flags = _flags(findings, floor)
            if status != "ok" or flags:
                any_issue = True
            rows.append((analyst, status, flags))

        if not any_issue:
            return ""

        block = _block(rows)
        if len(block.encode("utf-8")) > _SUMMARY_BYTE_LIMIT:
            # A tokenizer token consumes at least one byte. The byte ceiling
            # gives a conservative token bound without a tokenizer dependency.
            # Counts describe the eligible flags, leaving full findings in state.
            block = _block(rows, counts=True)
        return block
    except Exception:  # noqa: BLE001 - REQ-INV-004: render must never raise
        return ""


def get_quality(state) -> dict:
    """The analyst_quality mapping from a state, or the state if it is the mapping (REQ-FR-007)."""
    if not isinstance(state, Mapping):
        return {}
    quality = state.get("analyst_quality")
    if isinstance(quality, Mapping):
        return dict(quality)
    return dict(state)


def write_quality_summary(quality, path=None):
    """Write the rendered summary to a path, returning the Path (REQ-FR-008).

    Defaults to ``<persist_dir>/quality/summary.md``.
    """
    from pathlib import Path

    path = (
        Path(config.persist_dir()) / "quality" / "summary.md" if path is None else Path(path)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_quality_summary(quality), encoding="utf-8")
    return path
