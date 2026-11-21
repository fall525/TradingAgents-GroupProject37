"""Bounded admission and retrieval for validated Stage 4 experience."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from .records import ReviewRecord
from .review import FutureRunReview


class AcceptedMemoryStore:
    """Small append-only store for accepted review records.

    The store intentionally has no model or vector-search dependency. It is a
    deterministic boundary that can later be backed by the application's durable
    store without changing admission rules.
    """

    def __init__(self, records: Iterable[ReviewRecord] = ()) -> None:
        self._records: list[ReviewRecord] = []
        for record in records:
            self.add(record)

    def add(self, record: ReviewRecord) -> bool:
        if not isinstance(record, ReviewRecord):
            raise ValueError("memory store accepts ReviewRecord values")
        if record.status != "ACCEPTED":
            raise ValueError("only accepted review records can enter memory")
        if not record.window_at or not record.symbol:
            return False
        key = (record.decision_id, record.window_at)
        if any((item.decision_id, item.window_at) == key for item in self._records):
            return False
        self._records.append(record)
        return True

    def records(self) -> tuple[ReviewRecord, ...]:
        return tuple(self._records)


@dataclass(frozen=True)
class AdmissionResult:
    status: str
    admitted: bool
    reason: str


@dataclass(frozen=True)
class Candidate:
    symbol: str
    action: str
    quantity: int
    decision_at: str
    hard_limit: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("candidate symbol must be nonblank")
        if self.action not in {"BUY", "SELL", "HOLD"}:
            raise ValueError("candidate action must be BUY, SELL or HOLD")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity < 0:
            raise ValueError("candidate quantity must be a non-negative integer")
        if self.hard_limit is not None and (
            isinstance(self.hard_limit, bool) or not isinstance(self.hard_limit, int)
            or self.hard_limit < 0
        ):
            raise ValueError("hard_limit must be a non-negative integer or None")


@dataclass(frozen=True)
class CandidateResult:
    symbol: str
    action: str
    quantity: int
    reduced: bool
    reasons: tuple[str, ...]
    source_decisions: tuple[str, ...]


def _as_candidate(value: Candidate | Mapping[str, Any]) -> Candidate:
    if isinstance(value, Candidate):
        return value
    if isinstance(value, Mapping):
        return Candidate(
            symbol=value.get("symbol", ""),
            action=value.get("action", ""),
            quantity=value.get("quantity", value.get("approved_quantity")),
            decision_at=value.get("decision_at", ""),
            hard_limit=value.get("hard_limit"),
        )
    raise ValueError("candidate must be a Candidate or mapping")


def _before(value: str, as_of: str) -> bool:
    try:
        return date.fromisoformat(value[:10]) < date.fromisoformat(as_of[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError("decision_at and as_of must start with YYYY-MM-DD") from exc


def _on_or_before(value: str, as_of: str) -> bool:
    try:
        return date.fromisoformat(value[:10]) <= date.fromisoformat(as_of[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError("evaluation_at and as_of must start with YYYY-MM-DD") from exc


def admit_review(review: ReviewRecord, memory_store: AcceptedMemoryStore) -> AdmissionResult:
    """Admit one review only after its fixed-window validation succeeded."""
    if not isinstance(review, ReviewRecord):
        raise ValueError("review must be a ReviewRecord")
    if not isinstance(memory_store, AcceptedMemoryStore):
        raise ValueError("memory_store must be an AcceptedMemoryStore")
    if review.status == "PENDING":
        return AdmissionResult("PENDING", False, review.reason)
    if review.status == "REJECTED":
        return AdmissionResult("REJECTED", False, review.reason)
    added = memory_store.add(review)
    return AdmissionResult(
        "ACCEPTED" if added else "REJECTED",
        added,
        "accepted" if added else "duplicate decision and evaluation window",
    )


def suggest_reduction(
    candidate: Candidate | Mapping[str, Any],
    memory_store: AcceptedMemoryStore,
    as_of: str,
) -> CandidateResult:
    """Apply only prior same-symbol adverse experience to a candidate.

    Each prior accepted review where the actual scenario underperformed HOLD
    removes at most half of the candidate quantity. A suggestion never reverses
    direction, increases quantity, or exceeds the caller's hard limit.
    """
    current = _as_candidate(candidate)
    if not isinstance(memory_store, AcceptedMemoryStore):
        raise ValueError("memory_store must be an AcceptedMemoryStore")
    if current.action == "HOLD" or current.quantity == 0:
        return CandidateResult(current.symbol, "HOLD", 0, False, (), ())
    quantity = current.quantity
    reasons: list[str] = []
    source_ids: list[str] = []
    for review in memory_store.records():
        if (review.status != "ACCEPTED" or review.evaluation_at is None
                or not review.symbol or not review.window_at):
            continue
        if (review.decision_id in source_ids
                or not _before(review.decision_at, as_of)
                or not _on_or_before(review.evaluation_at, as_of)):
            continue
        if review.symbol.strip().upper() != current.symbol.strip().upper():
            continue
        if not review.scenarios:
            continue
        actual = next((item for item in review.scenarios if item.name == "ACTUAL"), None)
        hold = next((item for item in review.scenarios if item.name == "HOLD"), None)
        if actual is None or hold is None or actual.action != current.action:
            continue
        if actual.pnl < hold.pnl:
            reduction = max(1, quantity // 2)
            quantity = max(0, quantity - reduction)
            source_ids.append(review.decision_id)
            reasons.append(f"reduced after adverse accepted review {review.decision_id}")
            if quantity == 0:
                break
    if current.hard_limit is not None:
        quantity = min(quantity, current.hard_limit)
    action = current.action if quantity else "HOLD"
    return CandidateResult(
        current.symbol,
        action,
        quantity,
        quantity < current.quantity,
        tuple(reasons),
        tuple(source_ids),
    )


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
