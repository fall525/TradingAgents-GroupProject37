"""Evidence helpers for deterministic checks (REQ-FR-004, REQ-FR-005).

Resolves the currency an instrument is quoted in, so ID-3 can tell a genuine
mismatch from a bare-dollar shorthand. Suffixes follow the documented map; a
company-profile currency may refine the result (fail-open).
"""

import re as _re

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


_CLOSE_ROW = _re.compile(r"\|\s*close\s*\|\s*([\d,]+(?:\.\d+)?)\s*\|", _re.IGNORECASE)
_DATE_ROW = _re.compile(r"\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(-?[\d,]+(?:\.\d+)?)\s*\|")


def _to_float(raw):
    try:
        return float(str(raw).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _parse_snapshot(content: str, snapshot: dict) -> None:
    close_match = _CLOSE_ROW.search(content)
    if close_match:
        value = _to_float(close_match.group(1))
        if value is not None:
            snapshot["close"] = value
    recent = snapshot.setdefault("recent_closes", [])
    for match in _DATE_ROW.finditer(content):
        value = _to_float(match.group(2))
        if value is not None:
            recent.append(value)


def _parse_news(content: str) -> list[str]:
    headlines = []
    for line in content.splitlines():
        line = line.strip()
        if not line.startswith("### "):
            continue
        headline = line[4:]
        headline = _re.sub(r"\s*\(source:.*?\)\s*$", "", headline).strip()
        if headline:
            headlines.append(headline)
    return headlines


def build_evidence(messages, prefetch=()) -> dict:
    """Build check evidence from tool messages and prefetch records (REQ-FR-004).

    Parses ``get_verified_market_snapshot`` output into ``snapshot['close']`` and
    ``snapshot['recent_closes']``, and ``get_news`` headlines (plus prefetched
    ``news`` records) into ``news``.
    """
    snapshot: dict = {}
    news: list[str] = []
    for message in messages or ():
        if getattr(message, "tool_call_id", None) is None:
            continue
        name = getattr(message, "name", "") or ""
        content = getattr(message, "content", "")
        if not isinstance(content, str):
            continue
        if name == "get_verified_market_snapshot":
            _parse_snapshot(content, snapshot)
        elif name == "get_news":
            news.extend(_parse_news(content))
    for record in prefetch or ():
        if not isinstance(record, dict) or record.get("tool") != "news":
            continue
        detail = record.get("detail")
        if isinstance(detail, str):
            news.extend(_parse_news(detail))
    return {"snapshot": snapshot, "news": news}
