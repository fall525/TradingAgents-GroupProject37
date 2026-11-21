"""Persistent, deterministic records for Stage 4 decisions and reviews."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from tradingagents.dataflows.files import locked

from .approval import (
    AccountSnapshot,
    ApprovalLimits,
    ApprovalResult,
    BaselineRule,
    DecisionStatus,
)


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{field} must be a nonblank string")
    return value


def _validate_rule(rule: BaselineRule) -> None:
    validator = getattr(rule, "validate", None)
    if callable(validator):
        validator()
        return
    BaselineRule.from_values(
        alpha_buy=rule.alpha_buy,
        alpha_sell=rule.alpha_sell,
        version=rule.version,
    )


def _validate_limits(limits: ApprovalLimits) -> None:
    validator = getattr(limits, "validate", None)
    if callable(validator):
        validator()
        return
    ApprovalLimits.from_values(
        transaction_amount=limits.transaction_amount,
        concentration_weight=limits.concentration_weight,
        cash_reserve_ratio=limits.cash_reserve_ratio,
    )


@dataclass(frozen=True)
class DecisionRecord:
    """Immutable evidence for one Stage 4 approval decision.

    The record retains every numerical input used by approval. It is independent
    of the markdown memory log and can be serialized for replay or later review.
    """

    decision_id: str
    symbol: str
    decision_at: str
    action: str
    approval_status: DecisionStatus
    snapshot: AccountSnapshot
    rule: BaselineRule
    limits: ApprovalLimits
    reference_quantity: int | None
    approved_quantity: int | None
    binding_constraints: tuple[str, ...]
    account_after: dict[str, Any] | None
    review_status: str
    source_handoff: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        _text(self.decision_id, "decision_id")
        _text(self.symbol, "symbol")
        _text(self.decision_at, "decision_at")
        if self.action not in {"BUY", "SELL", "HOLD"}:
            raise ValueError("action must be BUY, SELL or HOLD")
        if not isinstance(self.approval_status, DecisionStatus):
            raise ValueError("approval_status must be a DecisionStatus")
        self.snapshot.validate()
        _validate_rule(self.rule)
        _validate_limits(self.limits)
        if self.snapshot.symbol.strip().upper() != self.symbol.strip().upper():
            raise ValueError("record symbol does not match snapshot symbol")
        for name, value in (("reference_quantity", self.reference_quantity),
                            ("approved_quantity", self.approved_quantity)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                raise ValueError(f"{name} must be a non-negative integer or None")
        if (self.approved_quantity is not None and self.reference_quantity is not None
                and self.approved_quantity > self.reference_quantity):
            raise ValueError("approved_quantity cannot exceed reference_quantity")
        if not isinstance(self.review_status, str) or not self.review_status.strip():
            raise ValueError("review_status must be nonblank")

    @classmethod
    def from_approval(
        cls,
        *,
        decision_id: str,
        decision_at: str,
        snapshot: AccountSnapshot,
        rule: BaselineRule,
        limits: ApprovalLimits,
        approval: ApprovalResult,
        review_status: str = "NOT_REQUIRED",
        source_handoff: Mapping[str, Any] | None = None,
    ) -> DecisionRecord:
        if not isinstance(approval, ApprovalResult):
            raise ValueError("approval must be an ApprovalResult")
        if approval.snapshot_id not in {None, snapshot.snapshot_id}:
            raise ValueError("approval snapshot does not match snapshot")
        return cls(
            decision_id=decision_id,
            symbol=snapshot.symbol,
            decision_at=decision_at,
            action=approval.action or "HOLD",
            approval_status=approval.status,
            snapshot=snapshot,
            rule=rule,
            limits=limits,
            reference_quantity=approval.reference_quantity,
            approved_quantity=approval.approved_quantity,
            binding_constraints=tuple(approval.binding_constraints),
            account_after=dict(approval.account_after) if approval.account_after is not None else None,
            review_status=review_status,
            source_handoff=dict(source_handoff) if source_handoff is not None else None,
        )

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["approval_status"] = self.approval_status.value
        return _json_value(value)


@dataclass(frozen=True)
class ScenarioOutcome:
    """One counterfactual account outcome at the same evaluation boundary."""

    name: str
    action: str
    quantity: int
    entry_price: Decimal
    outcome_price: Decimal
    initial_value: Decimal
    final_value: Decimal
    pnl: Decimal

    def to_dict(self) -> dict[str, Any]:
        return _json_value(asdict(self))


@dataclass(frozen=True)
class ReviewRecord:
    """A pending, rejected or accepted fixed-window review."""

    decision_id: str
    snapshot_id: str
    decision_at: str
    evaluation_at: str | None
    status: str
    reason: str
    scenarios: tuple[ScenarioOutcome, ...] = ()
    window_at: str | None = None
    symbol: str | None = None

    def __post_init__(self) -> None:
        _text(self.decision_id, "decision_id")
        _text(self.snapshot_id, "snapshot_id")
        _text(self.decision_at, "decision_at")
        if self.status not in {"PENDING", "REJECTED", "ACCEPTED"}:
            raise ValueError("status must be PENDING, REJECTED or ACCEPTED")
        _text(self.reason, "reason")
        if self.evaluation_at is not None:
            _text(self.evaluation_at, "evaluation_at")
            try:
                date.fromisoformat(self.evaluation_at[:10])
            except ValueError as exc:
                raise ValueError("evaluation_at must be an ISO date") from exc
        if self.window_at is not None:
            _text(self.window_at, "window_at")
            try:
                date.fromisoformat(self.window_at[:10])
            except ValueError as exc:
                raise ValueError("window_at must be an ISO date") from exc
        if self.symbol is not None:
            _text(self.symbol, "symbol")
        if self.status == "ACCEPTED" and not self.scenarios:
            raise ValueError("an accepted review requires scenarios")

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["scenarios"] = [scenario.to_dict() for scenario in self.scenarios]
        return _json_value(value)


class RecordStore:
    """Atomic JSON persistence for complete decision and review records."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, dict[str, dict[str, Any]]]:
        if not self.path.exists():
            return {"decisions": {}, "reviews": {}}
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or set(value) != {"decisions", "reviews"}:
            raise ValueError("record store has an invalid schema")
        if not all(isinstance(value[name], dict) for name in value):
            raise ValueError("record store collections must be mappings")
        return value

    def _save(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
        temporary.replace(self.path)

    def save_decision(self, record: DecisionRecord) -> bool:
        if not isinstance(record, DecisionRecord):
            raise ValueError("record must be a DecisionRecord")
        with locked(f"{self.path}.lock") as acquired:
            if not acquired:
                raise ValueError("record store lock is unavailable")
            value = self._load()
            payload = record.to_dict()
            existing = value["decisions"].get(record.decision_id)
            if existing is not None:
                if existing != payload:
                    raise ValueError("decision_id already contains a different record")
                return False
            value["decisions"][record.decision_id] = payload
            self._save(value)
            return True

    def save_review(self, record: ReviewRecord) -> bool:
        if not isinstance(record, ReviewRecord):
            raise ValueError("record must be a ReviewRecord")
        with locked(f"{self.path}.lock") as acquired:
            if not acquired:
                raise ValueError("record store lock is unavailable")
            value = self._load()
            window = record.window_at or record.evaluation_at or "pending"
            key = f"{record.decision_id}:{window}"
            if record.status == "PENDING":
                key += ":pending"
            payload = record.to_dict()
            existing = value["reviews"].get(key)
            if existing is not None:
                if existing != payload:
                    raise ValueError("review key already contains a different record")
                return False
            value["reviews"][key] = payload
            self._save(value)
            return True

    def load(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Return a JSON-compatible snapshot for audit and replay."""
        return self._load()
