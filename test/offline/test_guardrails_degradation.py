"""Degradation checks D-2 (REQ-FR-002) and D-3 (REQ-FR-003).

Contract under test: ``run_checks(analyst, report, ledger, evidence=None)``
returns``list[Finding]``. Ledger entries are dicts with ``tool``, ``args`` and
``outcome``; any ``outcome != "ok"`` marks a failed data dimension.

- REQ-FR-002: a failed dimension with no explicit declaration (EN
  ``unavailable|no data|not available``, CN ``无法获取|数据缺失|不可用``) produces a
  D-2 error finding; ``confidence=low`` alone does not count for sentiment.
- REQ-FR-003: a failed dimension with a directional term
  (``bullish|bearish|看涨|看跌|超买|超卖|strong|weak``) in the SAME blank-line
  paragraph as the dimension keyword produces a D-3 warn finding.
"""

import pytest
from tradingagents.guardrails.checks import run_checks


def _ledger(*with_failures: bool) -> list[dict]:
    """A ledger where each flag True adds one failed ('error') entry; none -> clean."""
    entries = []
    for failed in with_failures:
        entries.append(
            {
                "tool": "get_news",
                "args": {"ticker": "NVDA"},
                "outcome": "error" if failed else "ok",
            }
        )
    return entries


def _ids(findings) -> set[str]:
    return {getattr(f, "id", None) for f in findings}


def _by_id(findings, rule_id):
    return [f for f in findings if getattr(f, "id", None) == rule_id]


# ---------------------------------------------------------------------------
# REQ-FR-002: D-2 explicit declaration.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_d2_failed_undeclared_is_error():
    """REQ-FR-002: failed dimension + no declaration -> D-2 error (sample 1/3)."""
    report = "The company reported solid results and we remain constructive."
    findings = run_checks("news", report, _ledger(True))
    d2 = _by_id(findings, "D-2")
    assert d2, "expected a D-2 finding"
    assert d2[0].severity == "error"


@pytest.mark.unit
def test_d2_failed_declared_no_error():
    """REQ-FR-002: failed dimension + explicit EN declaration -> no D-2 (sample 2/3)."""
    report = "News data was unavailable this period, so the read is limited."
    findings = run_checks("news", report, _ledger(True))
    assert "D-2" not in _ids(findings)


@pytest.mark.unit
def test_d2_clean_no_error():
    """REQ-FR-002: clean ledger -> no D-2 (sample 3/3)."""
    report = "All sources returned normally and the picture is clear."
    findings = run_checks("news", report, _ledger(False))
    assert "D-2" not in _ids(findings)


@pytest.mark.unit
def test_d2_chinese_declaration_recognised():
    """REQ-FR-002: a Chinese declaration (数据缺失 / 无法获取) counts."""
    report = "本期数据缺失，结论仅供参考。"
    findings = run_checks("news", report, _ledger(True))
    assert "D-2" not in _ids(findings)


@pytest.mark.unit
def test_d2_sentiment_confidence_low_is_not_a_declaration():
    """REQ-FR-002: for sentiment, confidence=low alone is not a declaration."""
    report = "Sentiment reads neutral. confidence: low."
    findings = run_checks("sentiment", report, _ledger(True))
    d2 = _by_id(findings, "D-2")
    assert d2, "confidence=low must not suppress D-2"
    assert d2[0].severity == "error"


# ---------------------------------------------------------------------------
# REQ-FR-003: D-3 no directional conclusion for a failed dimension.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_d3_same_paragraph_direction_is_warn():
    """REQ-FR-003: failed dimension + direction term in same paragraph -> D-3 warn (1/3)."""
    report = "News sentiment is bullish despite the feed being empty."
    findings = run_checks("news", report, _ledger(True))
    d3 = _by_id(findings, "D-3")
    assert d3, "expected a D-3 finding"
    assert d3[0].severity == "warn"


@pytest.mark.unit
def test_d3_different_paragraph_no_warn():
    """REQ-FR-003: failed dimension and direction term in different paragraphs -> no D-3 (2/3)."""
    report = "News coverage could not be retrieved this week.\n\nThe broader tape looks bullish."
    findings = run_checks("news", report, _ledger(True))
    assert "D-3" not in _ids(findings)


@pytest.mark.unit
def test_d3_clean_no_warn():
    """REQ-FR-003: clean ledger -> no D-3 (3/3)."""
    report = "The tape looks bullish and news flow confirms it."
    findings = run_checks("news", report, _ledger(False))
    assert "D-3" not in _ids(findings)


@pytest.mark.unit
def test_d3_chinese_same_paragraph_is_warn():
    """REQ-FR-003: Chinese direction term (看涨) in the same paragraph as a failed dimension."""
    report = "新闻数据不可用，但情绪仍然看涨。"
    findings = run_checks("news", report, _ledger(True))
    d3 = _by_id(findings, "D-3")
    assert d3, "expected a D-3 finding"
    assert d3[0].severity == "warn"
