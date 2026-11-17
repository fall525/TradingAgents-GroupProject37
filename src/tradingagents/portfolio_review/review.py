"""Future Run Review records for Actual, Reference and HOLD outcomes."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from .approval import ApprovalResult, DecisionStatus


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
