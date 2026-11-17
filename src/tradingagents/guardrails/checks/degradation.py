"""Degradation checks: D-2 (REQ-FR-002) and D-3 (REQ-FR-003).

Both rules work from the ledger: an entry with ``outcome != "ok"`` marks a failed
data dimension. D-2 asks whether the report explicitly declares the failure; D-3
asks whether the report still draws a directional conclusion for that failed
dimension in the same paragraph.
"""

import difflib
import re
from collections.abc import Mapping

from tradingagents.guardrails.envelope import Finding

# REQ-FR-002: an explicit declaration, English or Chinese.
_DECLARATION_PATTERNS = (
    re.compile(r"unavailable", re.IGNORECASE),
    re.compile(r"no data", re.IGNORECASE),
    re.compile(r"not available", re.IGNORECASE),
    re.compile(r"无法获取"),
    re.compile(r"数据缺失"),
    re.compile(r"不可用"),
)

# REQ-FR-003: directional conclusion terms, English or Chinese.
_DIRECTIONAL_PATTERNS = (
    re.compile(r"bullish", re.IGNORECASE),
    re.compile(r"bearish", re.IGNORECASE),
    re.compile(r"看涨"),
    re.compile(r"看跌"),
    re.compile(r"超买"),
    re.compile(r"超卖"),
    re.compile(r"strong", re.IGNORECASE),
    re.compile(r"weak", re.IGNORECASE),
)

# Dimension keywords used by D-3, mapped per tool. A failed tool narrows the
# dimension to the keywords that describe its data in the report.
_TOOL_KEYWORDS = {
    "get_news": (r"news", r"news flow", r"headline", r"新闻", r"头条"),
    "get_global_news": (r"macro", r"global news", r"news", r"宏观经济", r"新闻"),
    "get_macro_indicators": (r"macro", r"fred", r"macro indicator", r"宏观"),
    "get_prediction_markets": (r"prediction market", r"polymarket", r"odds", r"预测市场"),
    "get_stock_data": (r"price", r"ohlcv", r"stock data", r"close", r"价格", r"股价"),
    "get_indicators": (r"indicator", r"technical", r"rsi", r"macd", r"技术指标", r"指标"),
    "get_verified_market_snapshot": (r"snapshot", r"price", r"snapshot", r"快照", r"价格"),
    "get_fundamentals": (r"fundamental", r"balance sheet", r"financial", r"基本面", r"财报"),
    "get_balance_sheet": (r"balance sheet", r"asset", r"liabilit", r"资产负债表"),
    "get_cashflow": (r"cash flow", r"cashflow", r"现金流"),
    "get_income_statement": (r"income statement", r"revenue", r"earnings", r"利润表", r"营收"),
    "get_insider_transactions": (r"insider", r"内幕", r"高管"),
    "stocktwits": (r"stocktwits", r"retail", r"social", r"散户"),
    "reddit": (r"reddit", r"social", r"community"),
}


def _failed_entries(entries) -> list[Mapping]:
    return [entry for entry in entries if entry.get("outcome") != "ok"]


def _has_declaration(report: str) -> bool:
    return any(pattern.search(report) for pattern in _DECLARATION_PATTERNS)


def _has_directional(text: str) -> bool:
    return any(pattern.search(text) for pattern in _DIRECTIONAL_PATTERNS)


def _keywords_for(tool: str) -> tuple[str, ...]:
    return _TOOL_KEYWORDS.get(tool, (r"data", r"数据"))


def _paragraphs(report: str) -> list[str]:
    """Split the report into blank-line-separated paragraphs (REQ-FR-003)."""
    return [chunk.strip() for chunk in re.split(r"\n\s*\n", report) if chunk.strip()]


def check_d2_declarations(analyst, report, entries) -> list[Finding]:
    """D-2: any failed dimension must be explicitly declared (REQ-FR-002).

    A single declaration in the report covers the failure: the requirement asks
    that the failure not be silent. ``confidence=low`` alone is not a declaration,
    so it simply fails the declaration patterns like any other ordinary text.
    """
    if not _failed_entries(entries):
        return []
    if _has_declaration(report):
        return []
    return [
        Finding(
            id="D-2",
            severity="error",
            message="A data dimension failed but the report does not declare it.",
            evidence="ledger contains a failed entry with no declaration in the report",
        )
    ]


def check_d3_directional(report, entries) -> list[Finding]:
    """D-3: no directional conclusion for a failed dimension in its paragraph (REQ-FR-003)."""
    failed = _failed_entries(entries)
    if not failed:
        return []

    findings: list[Finding] = []
    seen_keywords: set[str] = set()
    for paragraph in _paragraphs(report):
        if not _has_directional(paragraph):
            continue
        lowered = paragraph.lower()
        for entry in failed:
            tool = str(entry.get("tool", ""))
            for keyword in _keywords_for(tool):
                if keyword in seen_keywords:
                    continue
                if re.search(keyword, lowered):
                    seen_keywords.add(keyword)
                    findings.append(
                        Finding(
                            id="D-3",
                            severity="warn",
                            message=(
                                f"Directional conclusion in the same paragraph as the failed "
                                f"'{tool}' dimension."
                            ),
                            evidence=paragraph,
                        )
                    )
                    break
    return findings


# REQ-FR-004: the only indicator names a report may cite.
_WHITELIST_INDICATORS = (
    "close_50_sma",
    "close_200_sma",
    "close_10_ema",
    "macd",
    "macds",
    "macdh",
    "rsi",
    "boll",
    "boll_ub",
    "boll_lb",
    "atr",
    "vwma",
)

# REQ-FR-004: a number preceded by price context is treated as a price claim.
_PRICE_CONTEXT = re.compile(
    r"(?:closed at|price|trading at|last close|close of)\s*[:$]?\s*[$€£¥]?\s*"
    r"(\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
# A number using a currency symbol is a price claim regardless of wording.
_CURRENCY_NUMBER = re.compile(r"[$€£¥]\s*(\d[\d,]*(?:\.\d+)?)")
# Quoted headlines a report may cite.
_QUOTED = re.compile(r"\"([^\"]{1,300})\"|“([^”]{1,300})”")

_PRICE_TOLERANCE = 0.01
_HEADLINE_SIMILARITY = 0.8


def _to_float(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _collect_numbers(value, numbers: list[float]) -> None:
    """Recursively collect numbers from nested dicts/lists."""
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        numbers.append(float(value))
    elif isinstance(value, Mapping):
        for item in value.values():
            _collect_numbers(item, numbers)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_numbers(item, numbers)


def _snapshot_numbers(evidence) -> list[float]:
    """Every numeric value in the snapshot evidence (evidence['snapshot']), recursively."""
    if not isinstance(evidence, Mapping):
        return []
    snapshot = evidence.get("snapshot")
    if not isinstance(snapshot, Mapping):
        return []
    numbers: list[float] = []
    for value in snapshot.values():
        _collect_numbers(value, numbers)
    return numbers


def _called_indicators(entries) -> set[str]:
    """Indicator names actually passed to get_indicators, lower-cased."""
    called: set[str] = set()
    for entry in entries:
        if entry.get("tool") != "get_indicators":
            continue
        args = entry.get("args")
        if not isinstance(args, Mapping):
            continue
        raw = args.get("indicator", "")
        if not isinstance(raw, str):
            continue
        for name in raw.split(","):
            name = name.strip().lower()
            if name:
                called.add(name)
    return called


def _cited_indicators(report: str) -> set[str]:
    """Whitelisted indicators named in the report on exact token boundaries."""
    cited = set()
    for indicator in _WHITELIST_INDICATORS:
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(indicator)}(?![A-Za-z0-9_])", report):
            cited.add(indicator)
    return cited


def check_d4_unsourced(report: str, entries, evidence) -> list[Finding]:
    """D-4: the report must not cite data that was never fetched (REQ-FR-004).

    Three checks, each skipped when its evidence is absent/empty: indicators must
    have been called, price claims must match a snapshot number within 1%, and
    quoted headlines must resemble fetched news (difflib >= 0.8).
    """
    findings: list[Finding] = []

    called = _called_indicators(entries)
    for indicator in sorted(_cited_indicators(report) - called):
        findings.append(
            Finding(
                id="D-4",
                severity="error",
                message=f"Report cites '{indicator}' but it was never fetched.",
                evidence=f"get_indicators was never called with '{indicator}'",
            )
        )

    numbers = _snapshot_numbers(evidence)
    if numbers:
        for match in _PRICE_CONTEXT.finditer(report):
            raw = match.group(1)
            value = _to_float(raw)
            if value is None:
                continue
            if not any(abs(value - snap) <= _PRICE_TOLERANCE * abs(snap) for snap in numbers):
                findings.append(
                    Finding(
                        id="D-4",
                        severity="error",
                        message=f"Reported price {raw} does not match the verified snapshot.",
                        evidence=match.group(0),
                    )
                )
        for match in _CURRENCY_NUMBER.finditer(report):
            raw = match.group(1)
            value = _to_float(raw)
            if value is None:
                continue
            if not any(abs(value - snap) <= _PRICE_TOLERANCE * abs(snap) for snap in numbers):
                findings.append(
                    Finding(
                        id="D-4",
                        severity="error",
                        message=f"Currency figure {raw} does not match the verified snapshot.",
                        evidence=match.group(0),
                    )
                )

    news = _news_items(evidence)
    if news:
        for quote in _quoted_headlines(report):
            if len(quote.split()) < 3:
                continue
            best = 0.0
            for item in news:
                best = max(best, difflib.SequenceMatcher(None, quote, item).ratio())
            if best < _HEADLINE_SIMILARITY:
                findings.append(
                    Finding(
                        id="D-4",
                        severity="error",
                        message=f"Quoted headline is not supported by fetched news ({best:.2f}).",
                        evidence=quote,
                    )
                )

    return findings


def _news_items(evidence) -> list[str]:
    if not isinstance(evidence, Mapping):
        return []
    news = evidence.get("news")
    if not isinstance(news, list):
        return []
    return [item for item in news if isinstance(item, str) and item.strip()]


def _quoted_headlines(report: str) -> list[str]:
    quotes = []
    for match in _QUOTED.finditer(report):
        quote = match.group(1) or match.group(2) or ""
        quote = quote.strip()
        if quote:
            quotes.append(quote)
    return quotes
