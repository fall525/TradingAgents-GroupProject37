"""Currency consistency ID-3 (REQ-FR-005).

Expected currency suffix map: `.HK->HKD`, `.T->JPY`, `.L->GBp`, `.SS/.SZ->CNY`,
`.TO->CAD`, `.AX->AUD`, `.NS->INR`, `-USD->USD`, no suffix -> USD; a company
profile currency may refine it (fail-open). An explicit currency symbol/code that
conflicts with the expected currency yields an ID-3 warn finding; a bare ``$``
is exempt for non-USD instruments.
"""

import pytest

from tradingagents.guardrails.checks.currency import check_currency
from tradingagents.guardrails.evidence import resolve_expected_currency


def _ids(findings) -> set[str]:
    return {getattr(f, "id", None) for f in findings}


def _by_id(findings, rule_id):
    return [f for f in findings if getattr(f, "id", None) == rule_id]


# ---------------------------------------------------------------------------
# resolve_expected_currency: suffix map.
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("0700.HK", "HKD"),
        ("7203.T", "JPY"),
        ("VOD.L", "GBp"),
        ("600519.SS", "CNY"),
        ("000001.SZ", "CNY"),
        ("SHOP.TO", "CAD"),
        ("BHP.AX", "AUD"),
        ("INFY.NS", "INR"),
        ("BTC-USD", "USD"),
        ("AAPL", "USD"),
    ],
)
def test_resolve_expected_currency_suffix_map(symbol, expected):
    """REQ-FR-005: the documented suffix map resolves the expected currency."""
    assert resolve_expected_currency(symbol) == expected


@pytest.mark.unit
def test_profile_currency_refines_suffix():
    """REQ-FR-005: a profile currency refines/overrides the suffix-derived value."""
    assert resolve_expected_currency("0700.HK", profile_currency="CNY") == "CNY"


# ---------------------------------------------------------------------------
# check_currency: ID-3 warn on conflict; bare $ exempt for non-USD.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_hk_with_yen_warns():
    """REQ-FR-005: `.HK` + `¥` conflicts with HKD -> ID-3 warn."""
    findings = check_currency("The price is ¥350 per share.", "0700.HK")
    id3 = _by_id(findings, "ID-3")
    assert id3, "expected an ID-3 finding"
    assert id3[0].severity == "warn"


@pytest.mark.unit
def test_us_with_dollar_none():
    """REQ-FR-005: US instrument + `$` is consistent -> no ID-3."""
    findings = check_currency("The price is $180 per share.", "AAPL")
    assert "ID-3" not in _ids(findings)


@pytest.mark.unit
def test_hk_with_bare_dollar_is_exempt():
    """REQ-FR-005: a bare `$` on a non-USD instrument is exempt -> no ID-3."""
    findings = check_currency("The price is $350 per share.", "0700.HK")
    assert "ID-3" not in _ids(findings)


@pytest.mark.unit
def test_hk_with_usd_code_warns():
    """REQ-FR-005: `.HK` + `USD` code conflicts with HKD -> ID-3 warn."""
    findings = check_currency("Valuation shown in USD terms.", "0700.HK")
    id3 = _by_id(findings, "ID-3")
    assert id3, "expected an ID-3 finding"
    assert id3[0].severity == "warn"


@pytest.mark.unit
def test_hk_with_hkd_code_none():
    """REQ-FR-005: `.HK` + `HKD` code is consistent -> no ID-3."""
    findings = check_currency("Valuation shown in HKD terms.", "0700.HK")
    assert "ID-3" not in _ids(findings)


@pytest.mark.unit
def test_jp_with_yen_none():
    """REQ-FR-005: `.T` + `¥` is consistent with JPY -> no ID-3."""
    findings = check_currency("The price is ¥2500 per share.", "7203.T")
    assert "ID-3" not in _ids(findings)
