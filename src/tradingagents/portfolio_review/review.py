"""Future Run Review records for Actual, Reference and HOLD outcomes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from .approval import ApprovalResult, DecisionStatus
from .records import DecisionRecord, ReviewRecord, ScenarioOutcome


class FutureRunKind(StrEnum):
    ACTUAL = "actual"
    REFERENCE = "reference"
    HOLD = "hold"


def _price(value: Any, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"{name} must be a finite positive decimal")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite positive decimal") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{name} must be a finite positive decimal")
    return result


@dataclass(frozen=True)
class FutureRunReview:
    kind: FutureRunKind
    snapshot_id: str | None
    action: str
    entry_price: Decimal
    outcome_price: Decimal
    holding_days: int
    actual_quantity: int | None
    reference_quantity: int | None
    raw_return: Decimal
    alpha_return: Decimal

    @classmethod
    def from_approval(
        cls,
        approval: ApprovalResult,
        *,
        entry_price: Any,
        outcome_price: Any,
        holding_days: int,
        actual_quantity: int | None = None,
    ) -> FutureRunReview:
        if not isinstance(approval, ApprovalResult) or approval.status is not DecisionStatus.APPROVED:
            raise ValueError("future review requires an approved result")
        quantity = approval.approved_quantity
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
            raise ValueError("approved_quantity must be a non-negative integer")
        if not isinstance(approval.action, str) or approval.action not in {"BUY", "SELL", "HOLD"}:
            raise ValueError("approval action must be BUY, SELL or HOLD")
        if isinstance(holding_days, bool) or not isinstance(holding_days, int) or holding_days <= 0:
            raise ValueError("holding_days must be a positive integer")
        if actual_quantity is not None and (
            isinstance(actual_quantity, bool) or not isinstance(actual_quantity, int) or actual_quantity < 0
        ):
            raise ValueError("actual_quantity must be a non-negative integer")
        if actual_quantity is not None and actual_quantity > quantity:
            raise ValueError("actual_quantity exceeds the approved quantity")
        start = _price(entry_price, "entry_price")
        end = _price(outcome_price, "outcome_price")
        action = approval.action
        if action == "HOLD" and quantity:
            raise ValueError("HOLD approval action requires zero quantity")
        if action == "HOLD" or quantity == 0 or actual_quantity == 0:
            kind = FutureRunKind.HOLD
            action = "HOLD"
            raw_return = Decimal("0")
        else:
            kind = FutureRunKind.ACTUAL if actual_quantity is not None else FutureRunKind.REFERENCE
            try:
                raw_return = (end - start) / start
            except ArithmeticError as exc:
                raise ValueError("future review arithmetic could not be completed") from exc
            if not raw_return.is_finite():
                raise ValueError("future review arithmetic must produce a finite return")
            if action == "SELL":
                raw_return = -raw_return
        return cls(
            kind=kind,
            snapshot_id=approval.snapshot_id,
            action=action,
            entry_price=start,
            outcome_price=end,
            holding_days=holding_days,
            actual_quantity=actual_quantity,
            reference_quantity=approval.reference_quantity,
            raw_return=raw_return,
            alpha_return=raw_return,
        )

    def to_memory_update(self, reflection: str) -> dict[str, Any]:
        return {
            "raw_return": self.raw_return,
            "alpha_return": self.alpha_return,
            "holding_days": self.holding_days,
            "reflection": reflection,
        }


@dataclass(frozen=True)
class ReviewPlan:
    """A fixed evaluation window chosen before future prices are known."""

    holding_days: int
    evaluation_at: str | None

    def __post_init__(self) -> None:
        if isinstance(self.holding_days, bool) or not isinstance(self.holding_days, int):
            raise ValueError("holding_days must be an integer")
        if self.holding_days <= 0:
            raise ValueError("holding_days must be positive")
        if self.evaluation_at is not None:
            _parse_date(self.evaluation_at, "evaluation_at")


def _parse_date(value: str, name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be an ISO date")
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO date") from exc


def _scenario(record: DecisionRecord, name: str, quantity: int, outcome_price: Decimal) -> ScenarioOutcome:
    snapshot = record.snapshot
    entry_price = snapshot.price
    initial_value = snapshot.value
    if quantity < 0:
        raise ValueError("scenario quantity must be non-negative")
    if record.action == "BUY":
        cash = snapshot.cash - entry_price * quantity
        shares = snapshot.shares + quantity
    elif record.action == "SELL":
        cash = snapshot.cash + entry_price * quantity
        shares = snapshot.shares - quantity
    else:
        cash, shares = snapshot.cash, snapshot.shares
    if cash < 0 or shares < 0:
        raise ValueError(f"{name} scenario would create an invalid account")
    final_value = cash + shares * outcome_price
    return ScenarioOutcome(
        name=name,
        action=record.action if quantity else "HOLD",
        quantity=quantity,
        entry_price=entry_price,
        outcome_price=outcome_price,
        initial_value=initial_value,
        final_value=final_value,
        pnl=final_value - initial_value,
    )


def evaluate_review(
    record: DecisionRecord,
    review_plan: ReviewPlan,
    market_observations: Mapping[str, Any],
) -> ReviewRecord:
    """Evaluate Actual, Reference and HOLD at one fixed future boundary.

    Missing observations or an unreached evaluation boundary produce PENDING.
    Invalid identity, price or quantity data produce REJECTED. Future values are
    read only here and never mutate the original decision record.
    """
    if not isinstance(record, DecisionRecord):
        raise ValueError("record must be a DecisionRecord")
    if not isinstance(review_plan, ReviewPlan):
        raise ValueError("review_plan must be a ReviewPlan")
    if not isinstance(market_observations, Mapping):
        raise ValueError("market_observations must be a mapping")
    if review_plan.evaluation_at is None:
        return ReviewRecord(record.decision_id, record.snapshot.snapshot_id,
                            record.decision_at, None, "PENDING",
                            "evaluation window is not configured",
                            window_at=None, symbol=record.symbol.strip().upper())
    target = _parse_date(review_plan.evaluation_at, "evaluation_at")
    window_at = target.isoformat()
    symbol = record.symbol.strip().upper()
    observed_at = market_observations.get("price_at")
    if observed_at is None or market_observations.get("price") is None:
        return ReviewRecord(record.decision_id, record.snapshot.snapshot_id,
                            record.decision_at, None, "PENDING",
                            "future market observation is not available",
                            window_at=window_at, symbol=symbol)
    try:
        observed_date = _parse_date(observed_at, "price_at")
        decision_date = _parse_date(record.decision_at, "decision_at")
        observed_symbol = market_observations.get("symbol", symbol)
        if (not isinstance(observed_symbol, str)
                or observed_symbol.strip().upper() != symbol):
            raise ValueError("market observation symbol does not match the decision")
        if observed_date != target or target < decision_date:
            return ReviewRecord(record.decision_id, record.snapshot.snapshot_id,
                                record.decision_at, observed_at, "PENDING",
                                "evaluation window has not reached its fixed boundary",
                                window_at=window_at, symbol=symbol)
        outcome_price = _price(market_observations["price"], "outcome_price")
        actual_quantity = market_observations.get("actual_quantity", record.approved_quantity or 0)
        if (isinstance(actual_quantity, bool) or not isinstance(actual_quantity, int)
                or actual_quantity < 0
                or record.approved_quantity is None
                or actual_quantity > record.approved_quantity):
            raise ValueError("actual_quantity is outside the approved quantity")
        scenarios = (
            _scenario(record, "ACTUAL", actual_quantity, outcome_price),
            _scenario(record, "REFERENCE", record.reference_quantity or 0, outcome_price),
            _scenario(record, "HOLD", 0, outcome_price),
        )
    except (TypeError, ValueError, ArithmeticError) as exc:
        return ReviewRecord(record.decision_id, record.snapshot.snapshot_id,
                            record.decision_at, str(observed_at), "REJECTED", str(exc),
                            window_at=window_at, symbol=symbol)
    return ReviewRecord(record.decision_id, record.snapshot.snapshot_id,
                        record.decision_at, str(observed_at), "ACCEPTED",
                        "validated fixed-window review", scenarios,
                        window_at=window_at, symbol=symbol)
