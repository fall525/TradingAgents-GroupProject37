#!/usr/bin/env python3
"""Export-surface gate (REQ-INV-002).

Asserts the analyst/stage-1 export surface is intact: TOOLS tuples, the
``create_*_analyst(llm)`` signatures, ``take_turn(prompt, llm, tools, messages)``
and a non-empty ``turn.WRAP_UP`` string.
"""

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingagents.agents.analysts import (  # noqa: E402
    fundamentals_analyst,
    market_analyst,
    news_analyst,
    sentiment_analyst,
    turn,
)


def _params(func):
    return list(inspect.signature(func).parameters)


def main() -> int:
    problems = []
    for module in (market_analyst, news_analyst, fundamentals_analyst):
        tools = getattr(module, "TOOLS", None)
        if not isinstance(tools, tuple):
            problems.append(f"{module.__name__}.TOOLS is not a tuple")

    for name, factory in (
        ("create_market_analyst", market_analyst.create_market_analyst),
        ("create_news_analyst", news_analyst.create_news_analyst),
        ("create_fundamentals_analyst", fundamentals_analyst.create_fundamentals_analyst),
        ("create_sentiment_analyst", sentiment_analyst.create_sentiment_analyst),
    ):
        params = list(inspect.signature(factory).parameters.values())
        if len(params) != 1 or params[0].name != "llm":
            problems.append(f"{name} must accept exactly (llm), got {[p.name for p in params]}")

    if _params(turn.take_turn) != ["prompt", "llm", "tools", "messages"]:
        problems.append(f"take_turn params changed: {_params(turn.take_turn)}")

    if not isinstance(turn.WRAP_UP, str) or not turn.WRAP_UP:
        problems.append("turn.WRAP_UP is not a non-empty str")

    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    print("PASS: export surface")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
