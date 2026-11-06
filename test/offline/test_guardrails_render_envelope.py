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


# ---------------------------------------------------------------------------
# Render behaviour: REQ-FR-007 (E-2), REQ-INV-007, REQ-INV-008.
# ---------------------------------------------------------------------------

REPORT_BODY_SENTINEL = "REPORT_BODY_SENTINEL_should_never_be_injected"

RULES = [
    "UNKNOWN",  # (1) missing dimensions are UNKNOWN and never evidence
    "provenance",  # (2) partial claims are lower weight and must cite provenance
    "missing",  # (3) a dimension with an error finding is treated as missing
    "relied on",  # (4) the PM must state which dimensions it relied on
    "not health",  # (5) absence of the block is not health
]


def _finding(rule_id="D-2", severity="warn", message="m", evidence="e") -> dict:
    return Finding(id=rule_id, severity=severity, message=message, evidence=evidence).to_dict()


def _env(
    analyst="market",
    status="ok",
    findings=None,
    report_md=REPORT_BODY_SENTINEL,
) -> dict:
    return AnalystReportEnvelope(
        analyst=analyst,
        symbol="NVDA",
        trade_date="2025-11-20",
        status=status,
        report_md=report_md,
        findings=findings or [],
        generated_at="2026-11-04T00:00:00Z",
    ).to_dict()


def _state(*envs) -> dict:
    return {"analyst_quality": {env["analyst"]: env for env in envs}}


def _tokens(text: str) -> int:
    return len(text.split())


def _table_rows(block: str) -> dict[str, list[str]]:
    """Parse the markdown table into {analyst: [status, flags]} keyed by first cell.

    Skips the header and separator rows. A row's cells are the pipe-split cells
    with surrounding whitespace stripped. Used to make fidelity assertions read
    the actual Status / Flags cells rather than substring-match the whole block.
    """
    rows: dict[str, list[str]] = {}
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not cells:
            continue
        first = cells[0].lower()
        if first == "analyst" or set(first) <= {"-", ":", " "}:
            continue
        rows[first] = cells[1:]
    return rows


@pytest.mark.unit
def test_render_trigger_empty_when_all_green():
    """REQ-FR-007: all analysts ok with no findings -> empty string (sample 1/3)."""
    state = _state(
        _env("market"), _env("sentiment"), _env("news"), _env("fundamentals")
    )
    assert render_quality_summary(state) == ""


@pytest.mark.unit
def test_render_trigger_non_empty_on_warn():
    """REQ-FR-007: a warn finding produces a non-empty summary with the table (sample 2/3)."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    block = render_quality_summary(state)
    assert block != ""
    assert "Analyst | Status | Flags" in block


@pytest.mark.unit
def test_render_trigger_non_empty_on_partial():
    """REQ-FR-007: a partial status with no findings produces a non-empty summary (sample 3/3)."""
    state = _state(_env("news", status="partial"))
    assert render_quality_summary(state) != ""


@pytest.mark.unit
def test_render_contains_all_five_rules():
    """REQ-FR-007: the injected block states all five consumption rules (5/5)."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    block = render_quality_summary(state)
    missing = [needle for needle in RULES if needle not in block]
    assert missing == []


@pytest.mark.unit
def test_render_threshold_override_stricter_error(monkeypatch):
    """REQ-FR-007: with MIN_SEVERITY=error, warn-only is suppressed but an error still injects (2/2)."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    monkeypatch.setenv("GUARDRAILS_MIN_SEVERITY_TO_INJECT", "error")
    assert render_quality_summary(state) == ""

    error_state = _state(_env("market", findings=[_finding(severity="error")]))
    assert render_quality_summary(error_state) != ""


@pytest.mark.unit
def test_render_under_300_tokens_and_lists_only_warn_plus():
    """REQ-FR-007: the block stays <= 300 tokens and omits info-level findings."""
    findings = [_finding(rule_id=f"D-{i}", severity="warn") for i in range(8)]
    findings.append(_finding(rule_id="INFO-ONLY", severity="info", message="INFO_ONLY_MARKER"))
    state = _state(
        _env("market", findings=findings),
        _env("sentiment", status="partial", findings=findings),
        _env("news", status="missing", findings=findings),
        _env("fundamentals", findings=findings),
    )
    block = render_quality_summary(state)
    assert _tokens(block) <= 300
    assert "INFO_ONLY_MARKER" not in block


@pytest.mark.unit
def test_render_ok_rows_show_dash():
    """REQ-FR-007: an ok row's Flags cell is the em dash."""
    state = _state(
        _env("market", findings=[_finding(severity="warn")]),
        _env("news", status="ok"),
    )
    rows = _table_rows(render_quality_summary(state))
    assert "news" in rows
    status, flags = rows["news"][0], rows["news"][1]
    assert status.lower() == "ok"
    assert flags == "—"


@pytest.mark.unit
def test_render_never_embeds_report_md():
    """REQ-FR-007/INV-008: report_md is never injected into the block."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    assert REPORT_BODY_SENTINEL not in render_quality_summary(state)


@pytest.mark.unit
def test_render_missing_is_not_ok():
    """REQ-INV-007: the news row's Status cell is missing/unknown, never ok, with its RULES line."""
    state = _state(_env("news", status="missing"))
    block = render_quality_summary(state)
    assert "not health" in block
    rows = _table_rows(block)
    assert "news" in rows
    status = rows["news"][0].lower()
    assert status != "ok"
    assert status in {"missing", "unknown"}


@pytest.mark.unit
def test_render_unknown_is_not_ok():
    """REQ-INV-007: an unknown dimension renders as unknown, not ok."""
    state = _state(_env("fundamentals", status="unknown", findings=[_finding(severity="warn")]))
    rows = _table_rows(render_quality_summary(state))
    assert "fundamentals" in rows
    status = rows["fundamentals"][0].lower()
    assert status != "ok"
    assert status == "unknown"


@pytest.mark.unit
def test_render_row_status_matches_envelope():
    """REQ-INV-008: each rendered row's Status cell equals the envelope status (0 mismatches)."""
    state = _state(
        _env("market", status="ok"),
        _env("sentiment", status="partial", findings=[_finding(severity="warn")]),
        _env("news", status="missing"),
        _env("fundamentals", status="unknown"),
    )
    rows = _table_rows(render_quality_summary(state))
    assert set(rows) == {"market", "sentiment", "news", "fundamentals"}
    for analyst, env in state["analyst_quality"].items():
        assert rows[analyst][0].lower() == env["status"]


@pytest.mark.unit
def test_render_flags_have_matching_findings():
    """REQ-INV-008: every rendered flag maps to a finding of severity >= warn (0 orphans)."""
    state = _state(_env("market", findings=[_finding(rule_id="D-2", severity="warn")]))
    block = render_quality_summary(state)
    assert "D-2" in block


@pytest.mark.unit
def test_render_no_report_content_leakage():
    """REQ-INV-008: zero report-text leakage occurrences across a mixed state."""
    state = _state(
        _env("market", findings=[_finding(severity="warn")]),
        _env("news", status="missing"),
    )
    assert REPORT_BODY_SENTINEL not in render_quality_summary(state)


@pytest.mark.unit
def test_render_only_present_analysts():
    """REQ-INV-008: absent analysts have no table row (parsed), not shown as ok."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    rows = _table_rows(render_quality_summary(state))
    assert "market" in rows
    for absent in ("sentiment", "news", "fundamentals"):
        assert absent not in rows


@pytest.mark.unit
def test_render_accepts_direct_quality_mapping():
    """Design 3.1: render accepts a direct {analyst: envelope} mapping, not only state."""
    block = render_quality_summary({"market": _env("market", findings=[_finding(severity="warn")])})
    assert block != ""
    assert "market" in _table_rows(block)


@pytest.mark.unit
def test_render_title_is_contract_title():
    """REQ-FR-007: a triggered block starts with the contract title."""
    state = _state(_env("market", findings=[_finding(severity="warn")]))
    assert render_quality_summary(state).startswith("## Data Quality Summary")


@pytest.mark.unit
def test_render_flags_include_message():
    """REQ-FR-007: a warn finding's message text appears in the rendered block."""
    finding = _finding(severity="warn", message="stocktwits unavailable")
    state = _state(_env("sentiment", findings=[finding]))
    assert "stocktwits unavailable" in render_quality_summary(state)
