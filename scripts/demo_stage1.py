#!/usr/bin/env python3
"""Offline Stage 1 demo: quality envelopes, rendered summary, persistence and compaction.

Run with: python scripts/demo_stage1.py
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from tradingagents.guardrails.context import compact_for_send
from tradingagents.guardrails.envelope import AnalystReportEnvelope, Finding
from tradingagents.guardrails.render import render_quality_summary, write_quality_summary


def _envelope(analyst: str, status: str, findings=()) -> dict:
    return AnalystReportEnvelope(
        analyst=analyst,
        symbol="NVDA",
        trade_date="2025-11-20",
        status=status,
        report_md=f"{analyst} report body (not injected)",
        findings=[
            Finding(id=rule, severity=severity, message=message, evidence="demo")
            for rule, severity, message in findings
        ],
        generated_at="2026-11-11T00:00:00Z",
    ).to_dict()


def main() -> None:
    quality = {
        "market": _envelope("market", "ok"),
        "sentiment": _envelope(
            "sentiment",
            "partial",
            [("D-2", "error", "stocktwits unavailable (fetch failed)")],
        ),
        "news": _envelope("news", "missing"),
        "fundamentals": _envelope("fundamentals", "ok"),
    }

    print("== envelopes ==")
    for analyst, envelope in quality.items():
        print(f"{analyst:12} status={envelope['status']:8} findings={len(envelope['findings'])}")

    print("\n== rendered summary ==")
    block = render_quality_summary({"analyst_quality": quality})
    print(block)
    print(f"\nblock chars={len(block)} whitespace_tokens={len(block.split())}")

    print("\n== persistence ==")
    with tempfile.TemporaryDirectory() as directory:
        path = write_quality_summary(quality, Path(directory) / "summary.md")
        print(f"wrote {path} ({path.stat().st_size} bytes)")

    print("\n== send-time compaction ==")
    messages = []
    for index in range(15):
        call_id = f"call-{index}"
        messages.append(
            AIMessage(
                content="",
                tool_calls=[{"name": "get_stock_data", "args": {"symbol": "NVDA"}, "id": call_id}],
            )
        )
        messages.append(
            ToolMessage(
                content=f"round-{index}-" + ("x" * 3000),
                tool_call_id=call_id,
                name="get_stock_data",
            )
        )
    compacted = compact_for_send(messages)
    original_chars = sum(len(m.content) for m in messages if isinstance(m, ToolMessage))
    sent_chars = sum(len(m.content) for m in compacted if isinstance(m, ToolMessage))
    latest_original = [m.content for m in messages if isinstance(m, ToolMessage)][-1]
    latest_compacted = [m.content for m in compacted if isinstance(m, ToolMessage)][-1]
    print(f"original tool-result chars: {original_chars}")
    print(f"sent tool-result chars:     {sent_chars} ({sent_chars / original_chars:.1%})")
    print(f"latest result preserved:    {latest_original == latest_compacted}")
    print(f"older digest marker:        {'<digest:' in [m.content for m in compacted if isinstance(m, ToolMessage)][0]}")


if __name__ == "__main__":
    main()
