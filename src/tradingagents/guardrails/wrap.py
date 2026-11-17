"""Analyst node wrapper: grade the terminal report (REQ-FR-001..008, REQ-INV-001, REQ-INV-003).

``guard_analyst`` wraps one analyst node. It does not catch the node's exceptions
(fail-closed, REQ-INV-003) and never changes the report bytes (REQ-INV-001): on a
terminal turn it builds an envelope from the ledger and the checks and returns
the original result plus ``{"analyst_quality": {analyst: envelope}}``.
"""

import json
import os
from collections.abc import Mapping
from datetime import UTC

from tradingagents.dataflows.symbols import safe_ticker_component
from tradingagents.guardrails import config, policy
from tradingagents.guardrails.checks import run_checks
from tradingagents.guardrails.checks.currency import check_currency
from tradingagents.guardrails.envelope import AnalystReportEnvelope
from tradingagents.guardrails.evidence import build_evidence
from tradingagents.guardrails.ledger import build_ledger, consume_prefetch

_CANONICAL = {
    "social": "sentiment",
    "market": "market",
    "sentiment": "sentiment",
    "news": "news",
    "fundamentals": "fundamentals",
}


def _canonical_analyst(analyst: str) -> str:
    """Map the graph's wire key to the stable quality key (social -> sentiment)."""
    return _CANONICAL.get(str(analyst), str(analyst))


def _status(ledger) -> str:
    if not ledger:
        return "unknown"
    failed = [entry for entry in ledger if entry.get("outcome") != "ok"]
    if len(failed) == len(ledger):
        return "missing"
    if failed:
        return "partial"
    return "ok"


def _generated_at() -> str:
    from datetime import datetime

    return datetime.now(UTC).isoformat()


def _message_key(message):
    """A stable identity for a message so state and result histories dedupe."""
    for attr in ("id", "tool_call_id"):
        value = getattr(message, attr, None)
        if value:
            return (attr, value)
    tool_calls = getattr(message, "tool_calls", None) or ()
    if tool_calls:
        return ("tool_calls", tuple(str(call.get("id", "")) for call in tool_calls))
    return ("repr", repr(message))


def _merge_messages(*histories):
    """Concatenate message histories, dropping later duplicates by message identity."""
    merged = []
    seen = set()
    for history in histories:
        for message in history or ():
            key = _message_key(message)
            if key in seen:
                continue
            seen.add(key)
            merged.append(message)
    return merged


def _persist(envelope: dict, analyst: str) -> None:
    """Best-effort write to {persist_dir}/{ticker}/quality/{analyst}.quality.json (REQ-FR-008)."""
    try:
        if not config.persist_enabled():
            return
        root = config.persist_dir()
        if not root:
            return
        ticker = str(envelope.get("symbol", "")).strip() or "unknown"
        safe = safe_ticker_component(ticker)
        directory = os.path.join(root, safe, "quality")
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, f"{analyst}.quality.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(envelope, handle, ensure_ascii=False, indent=2)
    except ValueError:
        return
    except Exception:  # noqa: BLE001 - REQ-FR-008: persistence is best-effort
        return


def guard_analyst(*, analyst, report_key, node, tools=()):
    """Wrap one analyst node with terminal-round grading (REQ-FR-006, REQ-FR-008)."""
    quality_key = _canonical_analyst(analyst)

    def run_node(state):
        if not config.enabled():
            return node(state)

        result = node(state)

        if not isinstance(result, Mapping):
            return result
        report = result.get(report_key)
        if not isinstance(report, str) or not report:
            return result
        if not isinstance(state, Mapping):
            return result
        ticker = state.get("company_of_interest")
        trade_date = state.get("trade_date")
        if not ticker or not trade_date:
            return result

        merged_messages = _merge_messages(state.get("messages"), result.get("messages"))
        ledger = build_ledger(merged_messages)
        prefetch = consume_prefetch(quality_key)
        evidence = build_evidence(merged_messages, prefetch)
        if prefetch:
            ledger = [*prefetch, *ledger]
        try:
            findings = run_checks(quality_key, report, ledger, evidence)
            findings.extend(check_currency(report, str(ticker)))
        except Exception as exc:  # noqa: BLE001 - P-AN-5: a crashing checker is fail-open
            findings = [policy.checker_crash_finding(exc)]

        dimension_outcomes = {entry["tool"]: entry["outcome"] for entry in ledger}
        if quality_key == "sentiment":
            coverage = {"sources": dimension_outcomes}
        else:
            coverage = {"dimensions": dimension_outcomes}

        envelope = AnalystReportEnvelope(
            analyst=quality_key,
            symbol=str(ticker),
            trade_date=str(trade_date),
            status=_status(ledger),
            report_md=report,
            claims={"analyzed_symbol": str(ticker)},
            coverage=coverage,
            provenance=ledger,
            findings=findings,
            metrics={"tool_calls": len(ledger)},
            generated_at=_generated_at(),
        ).to_dict()

        _persist(envelope, quality_key)

        merged = dict(result)
        merged["analyst_quality"] = {quality_key: envelope}
        return merged

    def wrapped(state):
        try:
            return run_node(state)
        finally:
            # A failed model call, an empty reply or a disabled guard must not
            # leave this turn's prefetched sources for a later run on the worker.
            consume_prefetch(quality_key)

    return wrapped
