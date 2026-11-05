"""Guardrails can be disabled without side effects (REQ-FR-010).

With ``GUARDRAILS_ENABLED=false`` the layer is fully inert: the wrapper returns
the node's result unchanged (no ``analyst_quality``), render returns ``""``, and
no quality file is written.
"""

import pytest

from tradingagents.guardrails.render import render_quality_summary
from tradingagents.guardrails.wrap import guard_analyst

REPORT = "Report text."


def _state():
    return {
        "company_of_interest": "NVDA",
        "trade_date": "2025-11-20",
        "messages": [],
    }


@pytest.mark.unit
def test_disabled_wrapper_is_passthrough(monkeypatch, tmp_path):
    """REQ-FR-010: with the flag off, the wrapped node equals the node result."""
    monkeypatch.setenv("GUARDRAILS_ENABLED", "false")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(tmp_path))

    expected = {"news_report": REPORT}

    def node(state):
        return expected

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    result = wrapped(_state())

    assert result == expected
    assert "analyst_quality" not in result


@pytest.mark.unit
def test_disabled_render_returns_empty(monkeypatch):
    """REQ-FR-010: even with quality data present, render returns '' when disabled."""
    monkeypatch.setenv("GUARDRAILS_ENABLED", "false")
    state = {
        "analyst_quality": {
            "market": {
                "analyst": "market",
                "status": "missing",
                "findings": [{"id": "D-2", "severity": "error", "message": "m", "evidence": "e"}],
            }
        }
    }
    assert render_quality_summary(state) == ""


@pytest.mark.unit
def test_disabled_writes_no_quality_file(monkeypatch, tmp_path):
    """REQ-FR-010: no quality file is written when the flag is off."""
    monkeypatch.setenv("GUARDRAILS_ENABLED", "false")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(tmp_path))

    def node(state):
        return {"news_report": REPORT}

    wrapped = guard_analyst(analyst="news", report_key="news_report", node=node)
    wrapped(_state())

    assert list(tmp_path.rglob("*.quality.json")) == []
