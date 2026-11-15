"""Idempotent local account application for simulated portfolio approvals."""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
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


class AccountStore:
    """A small JSON-backed ledger with version and duplicate protections."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self._records: dict[str, dict[str, Any]] = {}
        self._versions: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self._records = dict(data.get("records", {}))
        self._versions = {key: int(value) for key, value in data.get("versions", {}).items()}

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"records": self._records, "versions": self._versions}
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(_json_value(payload), indent=2, sort_keys=True), encoding="utf-8")
        temporary.replace(self.path)

    def apply(
        self,
        snapshot: AccountSnapshot,
        approval: ApprovalResult,
        request_id: str | None = None,
    ) -> AccountApplyResult:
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
        snapshot.validate()
        if approval.status is not DecisionStatus.APPROVED or approval.account_after is None:
            raise ValueError("only an approved result can be applied to an account")
        key = request_id or f"{snapshot.symbol}:{snapshot.snapshot_id}"
        existing = self._records.get(key)
        if existing is not None:
            if existing["account_after"] != _json_value(approval.account_after):
                raise ValueError("duplicate request has different account result")
            return AccountApplyResult(
                transaction_id=existing["transaction_id"],
                account_after=dict(existing["account_after"]),
                idempotent=True,
                snapshot_id=snapshot.snapshot_id,
            )
        current = self._versions.get(snapshot.symbol, snapshot.account_version)
        if current != snapshot.account_version:
            raise ValueError("account version conflict")
        if approval.snapshot_id and approval.snapshot_id != snapshot.snapshot_id:
            raise ValueError("approval snapshot does not match account snapshot")
        transaction_id = f"{snapshot.symbol}:{snapshot.snapshot_id}:{approval.action}:{approval.approved_quantity}"
        account_after = _json_value(approval.account_after)
        self._records[key] = {
            "transaction_id": transaction_id,
            "snapshot_id": snapshot.snapshot_id,
            "account_after": account_after,
        }
        self._versions[snapshot.symbol] = int(account_after["account_version"])
        self._save()
        return AccountApplyResult(
            transaction_id=transaction_id,
            account_after=dict(account_after),
            idempotent=False,
            snapshot_id=snapshot.snapshot_id,
        )
