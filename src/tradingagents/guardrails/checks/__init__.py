"""Deterministic analyst quality checks (REQ-FR-002, REQ-FR-003, REQ-FR-004, REQ-FR-005).

``run_checks`` is the single registry entry point: it applies every check to one
analyst's report and ledger and returns the resulting ``Finding`` objects. New
rules are added here by calling another ``check_*`` function, not by building a
parallel system.
"""

from collections.abc import Mapping

from tradingagents.guardrails.envelope import Finding

from .degradation import check_d2_declarations, check_d3_directional, check_d4_unsourced


def run_checks(analyst, report, ledger, evidence=None) -> list[Finding]:
    """Run all checks for one analyst's report against its ledger (REQ-FR-002, REQ-FR-003).

    ``ledger`` is a sequence of entries ``{tool, args, outcome}``; any entry whose
    ``outcome`` is not ``"ok"`` marks a failed data dimension. ``evidence`` is
    reserved for checks that re-fetch or verify data (unused by D-2/D-3).
    """
    entries = [entry for entry in ledger if isinstance(entry, Mapping)]
    report = report if isinstance(report, str) else ""

    findings: list[Finding] = []
    findings.extend(check_d2_declarations(analyst, report, entries))
    findings.extend(check_d3_directional(report, entries))
    findings.extend(check_d4_unsourced(report, entries, evidence))
    return findings
