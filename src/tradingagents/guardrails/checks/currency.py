"""Currency consistency check ID-3 (REQ-FR-005).

An explicit currency symbol or code in the report must agree with the
instrument's quote currency. A bare ``$`` is shorthand and is exempt for non-USD
instruments; explicit codes (``USD``, ``HKD``, ...) and unambiguous symbols
(``¥ € £ HK$``) are checked. A conflict yields an ``ID-3`` warn finding.
"""

import re

from tradingagents.guardrails.envelope import Finding
from tradingagents.guardrails.evidence import resolve_expected_currency

# REQ-FR-005: explicit symbol -> the currencies it may legitimately denote.
_SYMBOL_CURRENCY = {
    "¥": {"JPY", "CNY"},
    "€": {"EUR"},
    "£": {"GBP", "GBp"},
    "HK$": {"HKD"},
}

# Codes are matched on token boundaries; bare "$" is intentionally absent.
_CODE_CURRENCIES = ("HKD", "USD", "JPY", "CNY", "EUR", "GBP", "GBp", "CAD", "AUD", "INR")


def _currencies_in(report: str, expected: str) -> set[str]:
    """Explicit currencies the report names, resolved to currency codes.

    An ambiguous symbol (``¥`` -> JPY or CNY) is resolved to the expected
    currency when it can denote it, so the symbol is not counted as a conflict.
    """
    found: set[str] = set()
    for symbol, currencies in _SYMBOL_CURRENCY.items():
        if symbol not in report:
            continue
        if expected in currencies or (
            expected == "GBp" and "GBP" in currencies
        ):
            found.add(expected)
        else:
            found |= currencies
    for code in _CODE_CURRENCIES:
        if re.search(rf"(?<![A-Za-z]){re.escape(code)}(?![A-Za-z])", report):
            found.add(code)
    return found


def _matches(expected: str, currency: str) -> bool:
    if currency == expected:
        return True
    # GBP and GBp are the same currency under different conventions.
    return {currency, expected} == {"GBP", "GBp"}


def check_currency(report, symbol, expected_currency=None) -> list[Finding]:
    """ID-3: explicit currency symbols/codes must match the quote currency (REQ-FR-005)."""
    if not isinstance(report, str):
        return []
    expected = expected_currency or resolve_expected_currency(symbol)

    findings: list[Finding] = []
    for currency in sorted(_currencies_in(report, expected)):
        if _matches(expected, currency):
            continue
        findings.append(
            Finding(
                id="ID-3",
                severity="warn",
                message=(
                    f"Report names currency {currency} but the instrument is quoted in {expected}."
                ),
                evidence=currency,
            )
        )
    return findings
