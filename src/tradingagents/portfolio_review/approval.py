"""Stage 4's deterministic minimum approval path.

The module accepts already-validated Stage 3 direction and injected account and
price inputs. It computes a Rule-based Reference quantity and applies the
configured approval limits. Account persistence and real market adapters are
intentionally outside this 11/9 minimum.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any


class DecisionStatus(StrEnum):
    APPROVED = "approved"
    REVIEW_REQUIRED = "review_required"
    BLOCKED = "blocked"


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _floor(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


@dataclass(frozen=True)
class AccountSnapshot:
    symbol: str
    currency: str
    cash: Decimal
    shares: int
    price: Decimal
    price_at: str
    account_source: str
    price_source: str
    input_mode: str
    snapshot_id: str
    account_version: int

    @classmethod
    def from_values(cls, **values: Any) -> AccountSnapshot:
        shares = values.get("shares")
        version = values.get("account_version")
        if isinstance(shares, bool) or not isinstance(shares, int):
            raise ValueError("shares must be an integer")
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError("account_version must be an integer")
        snapshot = cls(
            symbol=str(values.get("symbol", "")),
            currency=str(values.get("currency", "")),
            cash=_decimal(values.get("cash"), "cash"),
            shares=shares,
            price=_decimal(values.get("price"), "price"),
            price_at=str(values.get("price_at", "")),
            account_source=str(values.get("account_source", "")),
            price_source=str(values.get("price_source", "")),
            input_mode=str(values.get("input_mode", "")),
            snapshot_id=str(values.get("snapshot_id", "")),
            account_version=version,
        )
        snapshot.validate()
        return snapshot

    def validate(self) -> None:
        if not all((self.symbol, self.currency, self.price_at, self.account_source,
                    self.price_source, self.snapshot_id)):
            raise ValueError("symbol, currency, price_at, sources and snapshot_id are required")
        if self.input_mode not in {"simulated", "historical"}:
            raise ValueError("input_mode must be simulated or historical")
        if self.cash < 0 or self.shares < 0:
            raise ValueError("cash and shares must be non-negative")
        if self.price <= 0:
            raise ValueError("price must be positive")
        if self.account_version < 0:
            raise ValueError("account_version must be non-negative")

    @property
    def value(self) -> Decimal:
        return self.cash + self.price * self.shares


@dataclass(frozen=True)
class BaselineRule:
    alpha_buy: Decimal
    alpha_sell: Decimal
    version: str

    @classmethod
    def from_values(cls, *, alpha_buy: Any, alpha_sell: Any, version: str) -> BaselineRule:
        rule = cls(_decimal(alpha_buy, "alpha_buy"), _decimal(alpha_sell, "alpha_sell"), version)
        if not version or rule.alpha_buy < 0 or not 0 <= rule.alpha_sell <= 1:
            raise ValueError("invalid baseline rule")
        return rule


@dataclass(frozen=True)
class ApprovalLimits:
    transaction_amount: Decimal | None = None
    concentration_weight: Decimal | None = None
    cash_reserve_ratio: Decimal | None = None

    @classmethod
    def from_values(cls, **values: Any) -> ApprovalLimits:
        result = cls(
            transaction_amount=_optional_decimal(values.get("transaction_amount"), "transaction_amount"),
            concentration_weight=_optional_decimal(values.get("concentration_weight"), "concentration_weight"),
            cash_reserve_ratio=_optional_decimal(values.get("cash_reserve_ratio"), "cash_reserve_ratio"),
        )
        if result.transaction_amount is not None and result.transaction_amount < 0:
            raise ValueError("transaction_amount must be non-negative")
        if result.concentration_weight is not None and not 0 <= result.concentration_weight <= 1:
            raise ValueError("concentration_weight must be between 0 and 1")
        if result.cash_reserve_ratio is not None and not 0 <= result.cash_reserve_ratio <= 1:
            raise ValueError("cash_reserve_ratio must be between 0 and 1")
        return result


def _optional_decimal(value: Any, field: str) -> Decimal | None:
    return None if value is None else _decimal(value, field)


@dataclass(frozen=True)
class ApprovalResult:
    status: DecisionStatus
    action: str | None
    reference_quantity: int | None
    approved_quantity: int | None
    limits: dict[str, int]
    binding_constraints: tuple[str, ...]
    reason: str | None
    rule_version: str | None
    snapshot_id: str | None
    input_record: dict[str, str] | None
    account_after: dict[str, Any] | None


def approve(
    *,
    direction: str,
    snapshot: AccountSnapshot,
    rule: BaselineRule,
    limits: ApprovalLimits,
    review_status: str = "CLEARED",
) -> ApprovalResult:
    """Approve one fixed snapshot without writing an account."""
    try:
        snapshot.validate()
    except ValueError as exc:
        return _blocked(str(exc))

    action = str(direction).upper().strip()
    if action not in {"BUY", "SELL", "HOLD"}:
        return _blocked("direction must be BUY, SELL or HOLD")
    if review_status.upper() not in {"CLEARED", "NOT_REQUIRED"}:
        return ApprovalResult(
            status=DecisionStatus.REVIEW_REQUIRED,
            action=action,
            reference_quantity=None,
            approved_quantity=None,
            limits={},
            binding_constraints=(),
            reason=f"business review is {review_status}",
            rule_version=rule.version,
            snapshot_id=snapshot.snapshot_id,
            input_record=_input_record(snapshot),
            account_after=None,
        )

    reference = _reference_quantity(action, snapshot, rule)
    candidates = {"reference": reference}
    if action == "BUY":
        if limits.transaction_amount is not None:
            candidates["transaction_amount"] = _floor(limits.transaction_amount / snapshot.price)
        if limits.concentration_weight is not None:
            candidates["concentration"] = max(
                0,
                _floor((limits.concentration_weight * snapshot.value - snapshot.shares * snapshot.price) / snapshot.price),
            )
        if limits.cash_reserve_ratio is not None:
            candidates["cash_reserve"] = max(
                0,
                _floor((snapshot.cash - limits.cash_reserve_ratio * snapshot.value) / snapshot.price),
            )
    elif action == "SELL":
        candidates["existing_shares"] = snapshot.shares

    approved = max(0, min(candidates.values()))
    binding = tuple(name for name, quantity in candidates.items() if quantity == approved)
    effective_action = "HOLD" if approved == 0 else action
    cash_delta = snapshot.price * approved
    account_after = {
        "cash": snapshot.cash - cash_delta if action == "BUY" else snapshot.cash + cash_delta if action == "SELL" else snapshot.cash,
        "shares": snapshot.shares + approved if action == "BUY" else snapshot.shares - approved if action == "SELL" else snapshot.shares,
        "account_version": snapshot.account_version + (1 if approved else 0),
    }
    return ApprovalResult(
        status=DecisionStatus.APPROVED,
        action=effective_action,
        reference_quantity=reference,
        approved_quantity=approved,
        limits=candidates,
        binding_constraints=binding,
        reason=None if approved else "validated inputs produce zero executable quantity",
        rule_version=rule.version,
        snapshot_id=snapshot.snapshot_id,
        input_record=_input_record(snapshot),
        account_after=account_after,
    )


def _reference_quantity(action: str, snapshot: AccountSnapshot, rule: BaselineRule) -> int:
    if action == "BUY":
        return min(_floor(rule.alpha_buy * snapshot.value / snapshot.price), _floor(snapshot.cash / snapshot.price))
    if action == "SELL":
        return _floor(rule.alpha_sell * snapshot.shares)
    return 0


def _blocked(reason: str) -> ApprovalResult:
    return ApprovalResult(
        status=DecisionStatus.BLOCKED,
        action=None,
        reference_quantity=None,
        approved_quantity=None,
        limits={},
        binding_constraints=(),
        reason=reason,
        rule_version=None,
        snapshot_id=None,
        input_record=None,
        account_after=None,
    )


def _input_record(snapshot: AccountSnapshot) -> dict[str, str]:
    return {
        "symbol": snapshot.symbol,
        "currency": snapshot.currency,
        "price_at": snapshot.price_at,
        "account_source": snapshot.account_source,
        "price_source": snapshot.price_source,
        "input_mode": snapshot.input_mode,
        "snapshot_id": snapshot.snapshot_id,
        "account_version": str(snapshot.account_version),
    }
