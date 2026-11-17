"""Validated receiving data from the Stage 3 trader and risk discussion."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any


class HandoffError(ValueError):
    """Raised when a Stage 3 result cannot be received by Stage 4."""


_ACTION_LINE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*)?(?:action|direction|final transaction proposal)"
    r"(?:\*\*)?\s*:\s*(buy|sell|hold)\b",
    re.IGNORECASE | re.MULTILINE,
)
_ACTION_WORD = re.compile(r"\b(buy|sell|hold)\b", re.IGNORECASE)


def parse_direction(text: str) -> str:
    """Parse the Trader's explicit action without guessing from prose."""
    if not isinstance(text, str) or not text.strip():
        raise HandoffError("Stage 3 trader proposal is required")
    match = _ACTION_LINE.search(text)
    if match:
        return match.group(1).upper()
    matches = {value.upper() for value in _ACTION_WORD.findall(text)}
    if len(matches) == 1:
        return matches.pop()
    raise HandoffError("Stage 3 trader proposal has no unambiguous action")


def _quality_status(value: Any) -> str:
    if not isinstance(value, Mapping) or not value:
        return "ok"
    statuses = []
    for item in value.values():
        if isinstance(item, Mapping):
            statuses.append(str(item.get("status", "unknown")).lower())
        else:
            statuses.append(str(item).lower())
    return "ok" if statuses and all(item == "ok" for item in statuses) else "review"


def _fingerprint(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _integrated_state(state: Mapping[str, Any]) -> bool:
    """Recognize a Stage 3 state without guessing its voting mode."""
    risk = state.get("risk_debate_state")
    return (
        "stage3_control" in state
        or "stage3_vote" in state
        or "stage3_handoff" in state
        or (isinstance(risk, Mapping) and "stage3_handoff" in risk)
    )


def _stage3_options(configuration: Mapping[str, Any] | None) -> dict[str, Any]:
    required = {"round_limit", "voting_enabled"}
    allowed = required | {"weights", "evidence_policy"}
    if (
        not isinstance(configuration, Mapping)
        or not required <= configuration.keys()
        or not configuration.keys() <= allowed
    ):
        raise HandoffError("Saved Stage 3 configuration is required for integrated approval")
    return dict(configuration)


@dataclass(frozen=True)
class Stage3Handoff:
    """A stable, non-executable Stage 3 receipt consumed by Stage 4."""

    contract_version: str
    stage3_status: str
    symbol: str
    trade_date: str
    asset_type: str
    direction: str
    proposal: str
    risk_summary: str
    quality_status: str
    requires_review: bool
    review_reasons: tuple[str, ...]
    execution_authorized: bool
    source_fingerprint: str

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> Stage3Handoff:
        if not isinstance(value, Mapping):
            raise HandoffError("Stage 3 handoff must be a mapping")
        source = value.get("stage3_handoff", value)
        if not isinstance(source, Mapping):
            raise HandoffError("Stage 3 handoff payload must be a mapping")
        symbol = str(source.get("symbol", source.get("company_of_interest", ""))).strip()
        proposal = source.get("proposal", source.get("trader_investment_plan", ""))
        direction = source.get("direction", source.get("trader_action"))
        if direction is None:
            direction = parse_direction(proposal)
        direction = str(direction).upper().strip()
        quality = source.get("quality_status", source.get("quality", "unknown"))
        if isinstance(quality, Mapping):
            quality_value = _quality_status(quality)
        else:
            quality_value = str(quality).lower()
        reasons = source.get("review_reasons", ())
        if isinstance(reasons, str):
            reasons = (reasons,)
        elif isinstance(reasons, list):
            reasons = tuple(str(item) for item in reasons)
        elif not isinstance(reasons, tuple):
            reasons = tuple(reasons) if reasons else ()
        result = cls(
            contract_version=str(source.get("contract_version", "stage3.portfolio_handoff.v1")),
            stage3_status=str(source.get("stage3_status", "READY")).upper(),
            symbol=symbol,
            trade_date=str(source.get("trade_date", "")),
            asset_type=str(source.get("asset_type", "stock")),
            direction=direction,
            proposal=str(proposal),
            risk_summary=str(source.get("risk_summary", "")),
            quality_status=quality_value,
            requires_review=bool(source.get("requires_review", bool(reasons))),
            review_reasons=reasons,
            execution_authorized=bool(source.get("execution_authorized", False)),
            source_fingerprint=str(source.get("source_fingerprint", "")),
        )
        result.validate()
        if not result.source_fingerprint:
            payload = asdict(result)
            payload.pop("source_fingerprint")
            object.__setattr__(result, "source_fingerprint", _fingerprint(payload))
        return result

    @classmethod
    def from_state(
        cls,
        state: Mapping[str, Any],
        *,
        stage3_config: Mapping[str, Any] | None = None,
    ) -> Stage3Handoff:
        if not isinstance(state, Mapping):
            raise HandoffError("Agent state must be a mapping")
        if stage3_config is not None or _integrated_state(state):
            from tradingagents.agents.stage3_portfolio import read_stage3_result_handoff

            receipt = read_stage3_result_handoff(state, **_stage3_options(stage3_config))
            return cls._from_receipt(receipt, state["risk_debate_state"]["history"])
        if state.get("stage3_handoff") is not None:
            return cls.from_mapping(state["stage3_handoff"])
        risk = state.get("risk_debate_state")
        if not isinstance(risk, Mapping):
            raise HandoffError("Risk debate state is required for Stage 3 handoff")
        proposal = state.get("trader_investment_plan")
        if not isinstance(proposal, str) or not proposal.strip():
            raise HandoffError("Trader investment plan is required for Stage 3 handoff")
        quality = state.get("analyst_quality")
        quality_status = _quality_status(quality)
        reasons = ("evidence_quality",) if quality_status != "ok" else ()
        source = {
            "contract_version": "stage3.portfolio_handoff.v1",
            "stage3_status": "READY",
            "symbol": str(state.get("company_of_interest", "")),
            "trade_date": str(state.get("trade_date", "")),
            "asset_type": str(state.get("asset_type", "stock")),
            "direction": parse_direction(proposal),
            "proposal": proposal,
            "risk_summary": str(risk.get("history", "")),
            "quality_status": quality_status,
            "requires_review": bool(reasons),
            "review_reasons": reasons,
            "execution_authorized": False,
        }
        return cls.from_mapping(source)

    @classmethod
    def _from_receipt(
        cls, receipt: Mapping[str, Any], risk_summary: str
    ) -> Stage3Handoff:
        """Adapt a receipt already checked by the Stage 3 boundary reader."""
        return cls.from_mapping({
            "contract_version": receipt["contract_version"],
            "stage3_status": receipt["stage3_status"],
            "symbol": receipt["company_of_interest"],
            "trade_date": receipt["trade_date"],
            "asset_type": receipt["asset_type"],
            "direction": receipt["trader_action"].upper(),
            "proposal": receipt["trader_investment_plan"],
            "risk_summary": risk_summary,
            "quality_status": receipt["quality_status"],
            "requires_review": receipt["requires_portfolio_review"],
            "review_reasons": receipt["review_reasons"],
            "execution_authorized": receipt["execution_authorized"],
            "source_fingerprint": _fingerprint(receipt),
        })

    def validate(self) -> None:
        if self.contract_version != "stage3.portfolio_handoff.v1":
            raise HandoffError("unsupported Stage 3 handoff contract")
        if self.stage3_status != "READY":
            raise HandoffError("Stage 3 handoff is not READY")
        if not self.symbol or not self.trade_date or not self.proposal:
            raise HandoffError("Stage 3 handoff is missing required identity or proposal")
        try:
            if date.fromisoformat(self.trade_date).isoformat() != self.trade_date:
                raise ValueError
        except ValueError as exc:
            raise HandoffError("Stage 3 trade_date must use YYYY-MM-DD") from exc
        if self.direction not in {"BUY", "SELL", "HOLD"}:
            raise HandoffError("Stage 3 direction must be BUY, SELL or HOLD")
        if self.asset_type != "stock":
            raise HandoffError("Stage 4 currently supports stock handoffs")
        if self.execution_authorized:
            raise HandoffError("Stage 3 cannot authorize execution")

    @property
    def fingerprint(self) -> str:
        return self.source_fingerprint

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["review_reasons"] = list(self.review_reasons)
        value["fingerprint"] = self.fingerprint
        return value
