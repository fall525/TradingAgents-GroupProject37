"""Failure disposition for the checks layer (P-AN-5, runtime-policy-catalog).

A crashing checker must never block the analyst: the run continues and records a
single ``info`` finding. This version only annotates; it never suppresses a
report.
"""

from tradingagents.guardrails.envelope import Finding


def checker_crash_finding(exc) -> Finding:
    """The info finding recorded when a checker raises (P-AN-5)."""
    name = type(exc).__name__ if exc is not None else "Exception"
    message = str(exc) if exc is not None else ""
    return Finding(
        id="CHECK-ERROR",
        severity="info",
        message=f"A quality checker crashed ({name}); its checks were skipped.",
        evidence=message[:200],
    )


def disposition(severity: str) -> str:
    """How downstream should treat a finding of this severity (annotate-only)."""
    return "annotate"
