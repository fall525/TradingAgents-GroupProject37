"""Evidence helpers for deterministic checks (REQ-FR-004, REQ-FR-005).

Resolves the currency an instrument is quoted in, so ID-3 can tell a genuine
mismatch from a bare-dollar shorthand. Suffixes follow the documented map; a
company-profile currency may refine the result (fail-open).
"""

# REQ-FR-005: suffix -> quote currency, longest suffix wins.
_SUFFIX_MAP = (
    (".HK", "HKD"),
    (".T", "JPY"),
    (".L", "GBp"),
    (".SS", "CNY"),
    (".SZ", "CNY"),
    (".TO", "CAD"),
    (".AX", "AUD"),
    (".NS", "INR"),
    ("-USD", "USD"),
)


def resolve_expected_currency(symbol, profile_currency=None) -> str:
    """The currency an instrument is quoted in (REQ-FR-005).

    A non-empty ``profile_currency`` refines (overrides) the suffix-derived
    value; otherwise the suffix map decides, defaulting to USD.
    """
    if isinstance(profile_currency, str) and profile_currency.strip():
        return profile_currency.strip()

    symbol = symbol if isinstance(symbol, str) else ""
    upper = symbol.upper()
    for suffix, currency in _SUFFIX_MAP:
        if upper.endswith(suffix.upper()):
            return currency
    return "USD"
