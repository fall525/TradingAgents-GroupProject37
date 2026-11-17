"""Stage 4's deterministic approval engine.

The module accepts a validated direction and injected account and price inputs.
It computes a Rule-based Reference quantity and applies configured approval
limits. Account persistence is provided by the adjacent account store, while
market adapters remain caller-owned.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation, localcontext
from enum import StrEnum
from fractions import Fraction
from typing import Any


class DecisionStatus(StrEnum):
    APPROVED = "approved"
    REVIEW_REQUIRED = "review_required"
    BLOCKED = "blocked"


def _decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"{field} must be a finite decimal")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _validate_decimal(value: Any, field: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field} must be a finite Decimal")


def _floor(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def _concentration_quantity(snapshot: AccountSnapshot, weight: Decimal) -> int:
    """Floor the exact configured bound (REQ-INV-018), without Decimal rounding up."""
    if not weight:
        return 0
    # Establish trivial zero bounds before constructing exact integer ratios.
    # Upward rounding makes these safe even for a limit with a huge negative
    # exponent; converting that limit directly to Fraction could allocate an
    # enormous denominator merely to discover that no share is permitted.
    with localcontext() as context:
        context.rounding = ROUND_CEILING
        cash_ratio_upper = snapshot.cash / snapshot.price
        if cash_ratio_upper < 1:
            return 0
        upper = weight * (cash_ratio_upper + snapshot.shares) - snapshot.shares
        if upper < 1:
            return 0

    # Cancel common cash/price exponents before creating powers of ten.
    cash, price = snapshot.cash.as_tuple(), snapshot.price.as_tuple()
    ratio = Fraction(int(Decimal((0, cash.digits, 0))), int(Decimal((0, price.digits, 0))))
    exponent = cash.exponent - price.exponent
    ratio = ratio * 10 ** exponent if exponent >= 0 else ratio / 10 ** -exponent
    total = Fraction(weight) * (ratio + snapshot.shares)
    return max(0, total.numerator // total.denominator - snapshot.shares)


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
            symbol=_text(values.get("symbol"), "symbol"),
            currency=_text(values.get("currency"), "currency"),
            cash=_decimal(values.get("cash"), "cash"),
            shares=shares,
            price=_decimal(values.get("price"), "price"),
            price_at=_text(values.get("price_at"), "price_at"),
            account_source=_text(values.get("account_source"), "account_source"),
            price_source=_text(values.get("price_source"), "price_source"),
            input_mode=_text(values.get("input_mode"), "input_mode"),
            snapshot_id=_text(values.get("snapshot_id"), "snapshot_id"),
            account_version=version,
        )
        snapshot.validate()
        return snapshot

    def validate(self) -> None:
        for field in ("symbol", "currency", "price_at", "account_source", "price_source",
                      "snapshot_id", "input_mode"):
            value = getattr(self, field)
            if _text(value, field) != value:
                raise ValueError(f"{field} must not have surrounding whitespace")
        for field in ("cash", "price"):
            _validate_decimal(getattr(self, field), field)
        if isinstance(self.shares, bool) or not isinstance(self.shares, int):
            raise ValueError("shares must be an integer")
        if isinstance(self.account_version, bool) or not isinstance(self.account_version, int):
            raise ValueError("account_version must be an integer")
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
        rule = cls(_decimal(alpha_buy, "alpha_buy"), _decimal(alpha_sell, "alpha_sell"),
                   _text(version, "rule version"))
        rule.validate()
        return rule

    def validate(self) -> None:
        _validate_decimal(self.alpha_buy, "alpha_buy")
        _validate_decimal(self.alpha_sell, "alpha_sell")
        if _text(self.version, "rule version") != self.version:
            raise ValueError("rule version must not have surrounding whitespace")
        if self.alpha_buy < 0 or not 0 <= self.alpha_sell <= 1:
            raise ValueError("invalid baseline rule")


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
        result.validate()
        return result

    def validate(self) -> None:
        for field in ("transaction_amount", "concentration_weight", "cash_reserve_ratio"):
            value = getattr(self, field)
            if value is not None:
                _validate_decimal(value, field)
        if self.transaction_amount is not None and self.transaction_amount < 0:
            raise ValueError("transaction_amount must be non-negative")
        if self.concentration_weight is not None and not 0 <= self.concentration_weight <= 1:
            raise ValueError("concentration_weight must be between 0 and 1")
        if self.cash_reserve_ratio is not None and not 0 <= self.cash_reserve_ratio <= 1:
            raise ValueError("cash_reserve_ratio must be between 0 and 1")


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
        if not isinstance(snapshot, AccountSnapshot):
            raise ValueError("snapshot must be an AccountSnapshot")
        if not isinstance(rule, BaselineRule):
            raise ValueError("rule must be a BaselineRule")
        if not isinstance(limits, ApprovalLimits):
            raise ValueError("limits must be ApprovalLimits")
        snapshot.validate()
        rule.validate()
        limits.validate()
        action = _text(direction, "direction").upper()
        review = _text(review_status, "review_status").upper()
    except (ValueError, TypeError, ArithmeticError) as exc:
        return _blocked(str(exc))

    if action not in {"BUY", "SELL", "HOLD"}:
        return _blocked("direction must be BUY, SELL or HOLD")
    if review not in {"CLEARED", "NOT_REQUIRED"}:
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

    try:
        return _approve_validated(action, snapshot, rule, limits)
    except (ValueError, TypeError, ArithmeticError):
        return _blocked("approval arithmetic could not be completed")


def _approve_validated(
    action: str,
    snapshot: AccountSnapshot,
    rule: BaselineRule,
    limits: ApprovalLimits,
) -> ApprovalResult:
    reference = _reference_quantity(action, snapshot, rule)
    candidates = {"reference": reference}
    if action in {"BUY", "SELL"} and limits.transaction_amount is not None:
        candidates["transaction_amount"] = _floor(limits.transaction_amount / snapshot.price)
    if action == "BUY":
        if limits.concentration_weight is not None:
            candidates["concentration"] = _concentration_quantity(
                snapshot, limits.concentration_weight,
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
    if not account_after["cash"].is_finite() or account_after["cash"] < 0 or account_after["shares"] < 0:
        return _blocked("approval would produce an invalid account after-state")
    if limits.transaction_amount is not None and cash_delta > limits.transaction_amount:
        return _blocked("approval would exceed the transaction amount limit")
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
        "cash": str(snapshot.cash),
        "shares": str(snapshot.shares),
        "price": str(snapshot.price),
        "price_at": snapshot.price_at,
        "account_source": snapshot.account_source,
        "price_source": snapshot.price_source,
        "input_mode": snapshot.input_mode,
        "snapshot_id": snapshot.snapshot_id,
        "account_version": str(snapshot.account_version),
    }
