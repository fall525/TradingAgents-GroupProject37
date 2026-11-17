"""Idempotent local account application for simulated portfolio approvals."""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from threading import RLock
from typing import Any

from tradingagents.dataflows.files import locked

from .approval import AccountSnapshot, ApprovalResult, DecisionStatus


def _json_value(value: Any) -> Any:
    if hasattr(value, "as_tuple"):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


@dataclass(frozen=True)
class AccountApplyResult:
    transaction_id: str
    account_after: dict[str, Any]
    idempotent: bool
    snapshot_id: str


def _application_identity(snapshot: AccountSnapshot, approval: ApprovalResult) -> dict[str, Any]:
    """Bind one numerical account transition to the inputs that approved it."""
    if approval.snapshot_id != snapshot.snapshot_id:
        raise ValueError("approval snapshot does not match account snapshot")
    record = approval.input_record
    expected_record = {
        name: str(getattr(snapshot, name))
        for name in ("symbol", "currency", "cash", "shares", "price", "price_at", "account_source",
                     "price_source", "input_mode", "snapshot_id", "account_version")
    }
    if not isinstance(record, dict) or any(record.get(k) != v for k, v in expected_record.items()):
        raise ValueError("approval inputs do not match account snapshot")
    quantity = approval.approved_quantity
    reference = approval.reference_quantity
    if (isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0
            or isinstance(reference, bool) or not isinstance(reference, int) or reference < quantity):
        raise ValueError("approval quantities must be non-negative integers within the reference")
    if (not isinstance(approval.action, str) or approval.action not in {"BUY", "SELL", "HOLD"}
            or (approval.action == "HOLD") != (quantity == 0)):
        raise ValueError("approval action and quantity are inconsistent")
    after = approval.account_after
    if not isinstance(after, dict):
        raise ValueError("approval requires a numerical account result")
    cash, shares, version = (after.get(key) for key in ("cash", "shares", "account_version"))
    if (not isinstance(cash, Decimal) or not cash.is_finite() or cash < 0
            or isinstance(shares, bool) or not isinstance(shares, int) or shares < 0
            or isinstance(version, bool) or not isinstance(version, int)):
        raise ValueError("approval has an invalid account result")
    try:
        delta = snapshot.price * quantity
        expected_cash = snapshot.cash - delta if approval.action == "BUY" else (
            snapshot.cash + delta if approval.action == "SELL" else snapshot.cash
        )
        expected_shares = snapshot.shares + quantity if approval.action == "BUY" else (
            snapshot.shares - quantity if approval.action == "SELL" else snapshot.shares
        )
        matches = (cash == expected_cash and shares == expected_shares
                   and version == snapshot.account_version + bool(quantity))
    except ArithmeticError as exc:
        raise ValueError("account application arithmetic could not be completed") from exc
    if not matches:
        raise ValueError("approval account result does not match its action and quantity")
    return _json_value({"snapshot": asdict(snapshot), "approval": asdict(approval)})


class AccountStore:
    """A small JSON-backed ledger with version and duplicate protections."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self._apply_lock = RLock()
        self._records: dict[str, dict[str, Any]] = {}
        self._versions: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
            raise ValueError("account store requires a records mapping")
        versions = data.get("versions")
        if (not isinstance(versions, dict)
                or any(type(value) is not int or value < 0 for value in versions.values())):
            raise ValueError("account store versions must be non-negative integers")
        if any(not isinstance(value, dict) for value in data["records"].values()):
            raise ValueError("account store records must be mappings")
        self._records = dict(data["records"])
        self._versions = dict(versions)

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"records": self._records, "versions": self._versions}
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(_json_value(payload), indent=2, sort_keys=True, allow_nan=False),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def apply(
        self,
        snapshot: AccountSnapshot,
        approval: ApprovalResult,
        request_id: str | None = None,
    ) -> AccountApplyResult:
        with self._apply_lock:
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            context = locked(self.path) if self.path is not None else nullcontext(True)
            with context as acquired:
                if not acquired:
                    raise ValueError("account store lock is unavailable")
                self._load()
                return self._apply_unlocked(snapshot, approval, request_id)

    def _apply_unlocked(
        self,
        snapshot: AccountSnapshot,
        approval: ApprovalResult,
        request_id: str | None,
    ) -> AccountApplyResult:
        if not isinstance(snapshot, AccountSnapshot):
            raise ValueError("snapshot must be an AccountSnapshot")
        snapshot.validate()
        if (not isinstance(approval, ApprovalResult)
                or approval.status is not DecisionStatus.APPROVED or approval.account_after is None):
            raise ValueError("only an approved result can be applied to an account")
        if request_id is not None and (
            not isinstance(request_id, str) or not request_id.strip() or request_id != request_id.strip()
        ):
            raise ValueError("request_id must be a nonblank string without surrounding whitespace")
        key = request_id or f"{snapshot.symbol}:{snapshot.snapshot_id}"
        existing = self._records.get(key)
        if existing is not None:
            identity = _application_identity(snapshot, approval)
            expected = {
                "transaction_id": f"{snapshot.symbol}:{snapshot.snapshot_id}:{approval.action}:{approval.approved_quantity}",
                "snapshot_id": snapshot.snapshot_id,
                "account_after": _json_value(approval.account_after),
                "request_identity": identity,
            }
            try:
                matches = json.dumps(existing, sort_keys=True, allow_nan=False) == json.dumps(
                    expected, sort_keys=True, allow_nan=False,
                )
            except (TypeError, ValueError):
                matches = False
            if not matches:
                raise ValueError("duplicate request has different or unverifiable snapshot and approval")
            return AccountApplyResult(
                transaction_id=existing["transaction_id"],
                account_after=dict(existing["account_after"]),
                idempotent=True,
                snapshot_id=snapshot.snapshot_id,
            )
        current = self._versions.get(snapshot.symbol, snapshot.account_version)
        if current != snapshot.account_version:
            raise ValueError("account version conflict")
        identity = _application_identity(snapshot, approval)
        transaction_id = f"{snapshot.symbol}:{snapshot.snapshot_id}:{approval.action}:{approval.approved_quantity}"
        account_after = _json_value(approval.account_after)
        previous_records, previous_versions = dict(self._records), dict(self._versions)
        self._records[key] = {
            "transaction_id": transaction_id,
            "snapshot_id": snapshot.snapshot_id,
            "account_after": account_after,
            "request_identity": identity,
        }
        self._versions[snapshot.symbol] = int(account_after["account_version"])
        try:
            self._save()
        except (OSError, TypeError, ValueError):
            self._records, self._versions = previous_records, previous_versions
            raise
        return AccountApplyResult(
            transaction_id=transaction_id,
            account_after=dict(account_after),
            idempotent=False,
            snapshot_id=snapshot.snapshot_id,
        )
