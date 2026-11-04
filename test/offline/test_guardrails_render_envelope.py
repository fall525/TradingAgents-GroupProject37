"""Envelope contract (REQ-FR-006) and render safety (REQ-INV-004).

REQ-FR-006: every analyst reports an AnalystReportEnvelope with a fixed field set
(4/4 checks: schema_version="1.0", status enum, JSON round-trip, analyst enum).
REQ-INV-004: render_quality_summary returns a string for any input and never
raises, even on None / empty / malformed envelopes.
"""

import json

import pytest

from tradingagents.guardrails.envelope import AnalystReportEnvelope, Finding
from tradingagents.guardrails.render import render_quality_summary

ENVELOPE_KEYS = {
    "schema_version",
    "analyst",
    "symbol",
    "trade_date",
    "status",
    "report_md",
    "claims",
    "coverage",
    "provenance",
    "findings",
    "metrics",
    "generated_at",
}


def _envelope() -> AnalystReportEnvelope:
    return AnalystReportEnvelope(
        schema_version="1.0",
        analyst="market",
        symbol="NVDA",
        trade_date="2025-11-20",
        status="ok",
        report_md="report text",
        claims={},
        coverage={},
        provenance=[],
        findings=[],
        metrics={},
        generated_at="2026-11-04T00:00:00Z",
    )


@pytest.mark.unit
def test_envelope_has_exactly_twelve_keys():
    """REQ-FR-006: to_dict exposes exactly the 12 contract fields."""
    data = _envelope().to_dict()
    assert set(data.keys()) == ENVELOPE_KEYS
    assert len(data) == 12


@pytest.mark.unit
def test_envelope_contract_and_json_round_trip():
    """REQ-FR-006: 4/4 checks — version, status, analyst, JSON round-trip."""
    data = _envelope().to_dict()
    assert data["schema_version"] == "1.0"
    assert data["status"] in {"ok", "partial", "missing", "unknown"}
    assert data["analyst"] in {"market", "sentiment", "news", "fundamentals"}
    assert json.loads(json.dumps(data)) == data


@pytest.mark.unit
def test_finding_fields():
    """REQ-FR-006: a Finding carries id, severity, message and evidence."""
    finding = Finding(id="D-2", severity="error", message="missing data", evidence="p1")
    data = finding.to_dict()
    assert data["id"] == "D-2"
    assert data["severity"] == "error"
    assert data["message"] == "missing data"
    assert data["evidence"] == "p1"


@pytest.mark.unit
@pytest.mark.parametrize(
    "state",
    [
        None,  # REQ-INV-004: no state at all
        {},  # REQ-INV-004: empty state
        {"analyst_quality": {}},  # REQ-INV-004: present but empty quality
        {"analyst_quality": {"market": {"status": 123}}},  # REQ-INV-004: malformed envelope
    ],
)
def test_render_returns_str_without_raising(state):
    """REQ-INV-004: render returns a str and never raises for any input."""
    result = render_quality_summary(state)
    assert isinstance(result, str)


@pytest.mark.unit
def test_render_empty_without_quality():
    """REQ-INV-004: absent/empty quality renders as the empty string."""
    assert render_quality_summary(None) == ""
    assert render_quality_summary({}) == ""
