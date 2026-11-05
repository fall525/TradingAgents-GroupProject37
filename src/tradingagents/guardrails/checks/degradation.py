"""Degradation checks: D-2 (REQ-FR-002) and D-3 (REQ-FR-003).

Both rules work from the ledger: an entry with ``outcome != "ok"`` marks a failed
data dimension. D-2 asks whether the report explicitly declares the failure; D-3
asks whether the report still draws a directional conclusion for that failed
dimension in the same paragraph.
"""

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
