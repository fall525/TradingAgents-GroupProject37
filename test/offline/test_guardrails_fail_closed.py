"""Analyst runtime exceptions are not absorbed (REQ-INV-003, fail-closed).

A node that raises must propagate the same exception through ``guard_analyst``;
the wrapper must not catch it, degrade it, or write a quality file.
"""

import pytest

from tradingagents.guardrails.wrap import guard_analyst


def _state():
    return {
        "company_of_interest": "NVDA",
        "trade_date": "2025-11-20",
        "messages": [],
    }


@pytest.mark.unit
def test_exception_type_propagates_and_no_quality_file(monkeypatch, tmp_path):
    """REQ-INV-003: a RuntimeError propagates unchanged and no quality file is written."""
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(tmp_path))

    def node(state):
        raise RuntimeError("analyst failed")

    wrapped = guard_analyst(analyst="market", report_key="market_report", node=node)

    with pytest.raises(RuntimeError, match="analyst failed"):
        wrapped(_state())

    assert list(tmp_path.rglob("*.quality.json")) == []
