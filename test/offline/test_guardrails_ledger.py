"""Ledger outcome classification (REQ-FR-001, design alias D-1).

The ledger records every data fetch as a structured entry whose ``outcome`` is
classified into exactly six classes: ``no_data_sentinel``, ``unavailable_sentinel``,
``unavailable_placeholder``, ``error``, ``empty`` and ``ok``. Fit criterion
REQ-FR-001: 6/6 fixed injected samples classified correctly, asserted per case.
"""

import pytest

from tradingagents.guardrails.ledger import classify


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # REQ-FR-001: router sentinel for a symbol no vendor could serve.
        (
            "NO_DATA_AVAILABLE: No usable market data for X from any configured vendor.",
            "no_data_sentinel",
        ),
        # REQ-FR-001: router sentinel for an optional vendor that was not configured.
        (
            "DATA_UNAVAILABLE: optional macro_data could not be retrieved "
            "(VendorNotConfiguredError).",
            "unavailable_sentinel",
        ),
        # REQ-FR-001: StockTwits placeholder carries a source name and no data.
        ("<stocktwits unavailable: HTTPError>", "unavailable_placeholder"),
        # REQ-FR-001: Reddit placeholder is still an unavailable placeholder, not empty.
        (
            "<Reddit unavailable: fetch failed (HTTPError); "
            "this is not an absence of discussion>",
            "unavailable_placeholder",
        ),
        # REQ-FR-001: a ToolNode tool-not-found message is a tool error.
        (
            "Error: get_foo is not a valid tool, try one of [get_stock_data].\n "
            "Please fix your mistakes.",
            "error",
        ),
        # REQ-FR-001: an empty result (after stripping whitespace) is "empty".
        ("", "empty"),
        ("   \n", "empty"),
        # REQ-FR-001: a real payload is a success.
        ("date,close\n2025-11-20,182.36", "ok"),
    ],
)
def test_classify_outcome(text, expected):
    """REQ-FR-001: each fixed sample maps to its exact outcome class (6/6)."""
    assert classify(text) == expected


@pytest.mark.unit
def test_build_ledger_records_three_calls():
    """REQ-FR-001/FR-009: each of three tool calls becomes a full provenance entry."""
    from langchain_core.messages import AIMessage, ToolMessage

    from tradingagents.guardrails.ledger import build_ledger

    calls = [
        ("get_stock_data", {"symbol": "NVDA"}, "date,close\n2025-11-20,182.36"),
        ("get_indicators", {"indicator": "rsi"}, "rsi rows"),
        ("get_news", {"ticker": "NVDA"}, "DATA_UNAVAILABLE: down"),
    ]
    messages = []
    for index, (name, args, result) in enumerate(calls):
        message = AIMessage(
            content="",
            tool_calls=[{"name": name, "args": args, "id": f"call-{index}"}],
        )
        messages.append(message)
        messages.append(ToolMessage(content=result, tool_call_id=f"call-{index}", name=name))

    ledger = build_ledger(messages)

    assert len(ledger) == 3
    for entry in ledger:
        assert "tool" in entry
        assert "args" in entry
        assert "outcome" in entry
        assert "vendor_chain" in entry
    assert [entry["outcome"] for entry in ledger] == ["ok", "ok", "unavailable_sentinel"]
