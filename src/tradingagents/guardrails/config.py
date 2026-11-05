"""Guardrails environment configuration (REQ-FR-007, REQ-FR-008, REQ-COST-001).

Reads ``GUARDRAILS_*`` environment variables directly; ``default_config.py`` is
never modified. Values are parsed on each call so tests can override them.
"""

import os

_SEVERITY_ORDER = {"info": 0, "warn": 1, "error": 2}


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off", ""}


def enabled() -> bool:
    """Whether the guardrails layer runs at all (GUARDRAILS_ENABLED, default true)."""
    return _as_bool(os.environ.get("GUARDRAILS_ENABLED"), True)


def persist_enabled() -> bool:
    """Whether quality files are written (GUARDRAILS_PERSIST, default true)."""
    return _as_bool(os.environ.get("GUARDRAILS_PERSIST"), True)


def persist_dir() -> str:
    """Root directory for quality files (never empty).

    Precedence: ``GUARDRAILS_PERSIST_DIR``, then ``TRADINGAGENTS_RESULTS_DIR``,
    then ``~/.tradingagents/logs`` (REQ-FR-008).
    """
    for name in ("GUARDRAILS_PERSIST_DIR", "TRADINGAGENTS_RESULTS_DIR"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return os.path.join(os.path.expanduser("~"), ".tradingagents", "logs")


def min_severity_to_inject() -> str:
    """The injection floor for the quality summary (default warn)."""
    value = os.environ.get("GUARDRAILS_MIN_SEVERITY_TO_INJECT", "warn").strip().lower()
    return value if value in _SEVERITY_ORDER else "warn"


def severity_rank(severity: str) -> int:
    """Rank a severity so callers can compare against the injection floor."""
    return _SEVERITY_ORDER.get(str(severity).strip().lower(), 0)


def compact_enabled() -> bool:
    """Whether send-time compaction runs (GUARDRAILS_COMPACT, default true)."""
    return _as_bool(os.environ.get("GUARDRAILS_COMPACT"), True)


def compact_threshold_chars() -> int:
    """The character threshold above which older tool results are digested (default 2000)."""
    raw = os.environ.get("GUARDRAILS_COMPACT_THRESHOLD_CHARS")
    try:
        return int(raw) if raw is not None else 2000
    except (TypeError, ValueError):
        return 2000
