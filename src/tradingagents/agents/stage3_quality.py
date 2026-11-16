"""Read-only Stage 3 adapter for the analyst team's documented quality envelope.

This module does not depend on, or implement, the upstream guardrails package.
It keeps the original reports in state while restricting evidence sent to the
Trader and risk models when the envelope marks it unusable.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

REPORT_KEYS = {
    "market": "market_report",
    "sentiment": "sentiment_report",
    "news": "news_report",
    "fundamentals": "fundamentals_report",
}
STATUSES = frozenset({"ok", "partial", "missing", "unknown"})
SUPPORTED_SCHEMA = "1.0"


def legacy_quality_absent(state: Mapping[str, Any]) -> bool:
    """Only absent, null or empty quality channels permit the legacy policy."""
    value = state.get("analyst_quality")
    return value is None or isinstance(value, dict) and not value


def _assessment(state: Mapping[str, Any], analyst: str) -> tuple[str, bool, str]:
    report = state.get(REPORT_KEYS[analyst], "")
    if not isinstance(report, str) or not report.strip():
        return "missing", True, "report content unavailable"
    if re.match(
        r"^\s*(?:\[ANALYST FAILED\]|NO_DATA_AVAILABLE:|DATA_UNAVAILABLE:)",
        report, re.IGNORECASE,
    ):
        return "missing", True, "explicit failure report"
    quality = state.get("analyst_quality")
    if quality is not None and not isinstance(quality, Mapping):
        return "unknown", True, "malformed quality channel"
    if quality is None or analyst not in quality:
        return "unknown", False, "quality metadata unavailable"
    item = quality[analyst]
    if not isinstance(item, Mapping):
        return "unknown", True, "malformed quality envelope"
    try:
        json.dumps(item, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return "unknown", True, "quality envelope is not JSON compatible"
    identities = {
        "schema_version": SUPPORTED_SCHEMA,
        "analyst": analyst,
        "symbol": state.get("company_of_interest"),
        "trade_date": state.get("trade_date"),
        "report_md": state.get(REPORT_KEYS[analyst]),
    }
    if any(not isinstance(item.get(key), str) or item[key] != value
           for key, value in identities.items()):
        return "unknown", True, "unsupported schema or report identity mismatch"
    status = item.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        return "unknown", True, "invalid quality status"
    findings = item.get("findings")
    if not isinstance(findings, list) or any(
        not isinstance(finding, Mapping)
        or finding.get("severity") not in ("info", "warn", "error")
        for finding in findings
    ):
        return "unknown", True, "invalid quality findings"
    if any(finding["severity"] == "error" for finding in findings):
        return "missing", True, "report-level error finding"
    if status == "missing":
        return status, True, "report unavailable"
    if any(finding.get("id") == "CHECK-ERROR" for finding in findings):
        return "unknown", True, "quality checks did not complete"
    if status == "partial":
        return status, False, "incomplete source coverage"
    if status == "unknown":
        return status, False, "quality could not be established"
    if any(finding["severity"] == "warn" for finding in findings):
        return "partial", False, "warning requires corroboration"
    return "ok", False, ""


def quality_statuses(state: Mapping[str, Any] | None) -> dict[str, str]:
    state = state if isinstance(state, Mapping) else {}
    return {analyst: _assessment(state, analyst)[0] for analyst in REPORT_KEYS}


def report_for_stage3(state: Mapping[str, Any], analyst: str) -> str:
    """Return a model-facing view without changing the report stored in state."""
    if analyst not in REPORT_KEYS:
        raise ValueError("Unsupported analyst name")
    report = state.get(REPORT_KEYS[analyst], "")
    report = report if isinstance(report, str) else ""
    if not report.strip():
        return ""
    status, exclude, reason = _assessment(state, analyst)
    if exclude:
        return f"[UNAVAILABLE {analyst} report: {reason}. Do not use as directional evidence.]"
    if status in ("partial", "unknown") and report and state.get("analyst_quality"):
        return f"[Quality {status}: requires corroboration.]\n{report}"
    return report


def render_stage3_quality_summary(state: Mapping[str, Any] | None = None) -> str:
    """Compact consumer rules, with no raw findings or tool output interpolation."""
    if not isinstance(state, Mapping) or not state.get("analyst_quality"):
        return ""
    assessments = {analyst: _assessment(state, analyst) for analyst in REPORT_KEYS}
    issues = [f"{analyst}: {status} ({reason})"
              for analyst, (status, _, reason) in assessments.items() if status != "ok"]
    if not issues:
        return ""
    return (
        "\n\nAnalyst evidence quality\n" + "\n".join(issues)
        + "\nMissing or excluded reports provide no bullish or bearish evidence. "
        "Partial or unknown evidence requires independent corroboration and a stated limitation. "
        "Do not use it as the sole basis for a proposal, a price level or a risk argument. "
        "These rules also apply to claims repeated in the research plan or earlier debate. "
        "Preserve the distinction between data quality and investment direction."
    )


def quality_fingerprint(state: Mapping[str, Any]) -> str:
    """Freeze JSON-compatible metadata including provenance, not just statuses.

    Invalid non-JSON values are represented by the effective unknown assessment.
    Such metadata never becomes a healthy envelope through this fallback.
    """
    value = {"present": "analyst_quality" in state, "value": state.get("analyst_quality")}
    try:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        quality = state.get("analyst_quality")
        entries = []
        if isinstance(quality, Mapping):
            for key, item in quality.items():
                # A malformed row must not erase another row's usable provenance.
                try:
                    row = json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(",", ":"))
                except (TypeError, ValueError, RecursionError):
                    try:
                        row = json.dumps(item, ensure_ascii=False, allow_nan=False,
                                         separators=(",", ":"))
                    except (TypeError, ValueError, RecursionError):
                        row = json.dumps({"malformed_type": type(item).__qualname__})
                try:
                    name = json.dumps(key, ensure_ascii=False, allow_nan=False)
                except (TypeError, ValueError, RecursionError):
                    name = json.dumps({"malformed_type": type(key).__qualname__})
                entries.append((name, row))
        encoded = json.dumps({"malformed": True, "present": "analyst_quality" in state,
                              "entries": sorted(entries), "statuses": quality_statuses(state)},
                             sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
