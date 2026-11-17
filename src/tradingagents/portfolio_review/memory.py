"""Adapters that feed Future Run Review outcomes into the existing memory log."""

from __future__ import annotations

from typing import Any

from .review import FutureRunReview


def apply_memory_feedback(
    memory_log: Any,
    ticker: str,
    trade_date: str,
    review: FutureRunReview,
    reflection: str,
    *,
    resolution_date: str | None = None,
) -> bool:
    """Settle one pending decision using the review's outcome."""
    if not isinstance(reflection, str) or not reflection.strip():
        raise ValueError("reflection must be non-empty")
    update = review.to_memory_update(reflection)
    return memory_log.update_with_outcome(
        ticker=ticker,
        trade_date=trade_date,
        resolution_date=resolution_date,
        **update,
    )
