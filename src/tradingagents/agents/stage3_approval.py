"""Bind a completed advisory run to the existing simulated approval module.

No account or quote is inferred from model prose. Review records are supplied
by the caller's review process. Their binding detects stale inputs, not an
untrusted caller that replaces the entire record and state together.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, DecimalException
from typing import Any

from tradingagents.agents.rating import extract_pm_rating
from tradingagents.agents.stage3_guard import Stage3ContractError
from tradingagents.agents.stage3_portfolio import (
    RECORD_KEY,
    Stage3PortfolioHandoff,
    read_stage3_result_handoff,
)
from tradingagents.dataflows.date_window import get_current_date
from tradingagents.dataflows.symbols import crypto_base, normalize_symbol
from tradingagents.portfolio_review.approval import (
    AccountSnapshot,
    ApprovalLimits,
    ApprovalResult,
    BaselineRule,
    DecisionStatus,
    approve,
)
from tradingagents.reliability import record_reliability

RATING_ACTIONS = {
    "Buy": "BUY", "Overweight": "BUY", "Hold": "HOLD",
    "Underweight": "SELL", "Sell": "SELL",
}

# Crypto quote assets and the fiat currencies recognized by the symbol resolver.
_PAIR_QUOTES = {
    "BTC", "DAI", "ETH", "USDC", "USDT",
    "AUD", "BRL", "CAD", "CHF", "CNH", "CNY", "DKK", "EUR", "GBP", "HKD",
    "INR", "JPY", "KRW", "MXN", "NOK", "NZD", "PLN", "RUB", "SEK", "SGD",
    "THB", "TRY", "USD", "ZAR",
}


def _is_quoted_pair(symbol: str) -> bool:
    for quote in _PAIR_QUOTES:
        if symbol.endswith(quote):
            base = symbol.removesuffix(quote)
            if base.endswith(("-", "/", "_")):
                return True
            # An undelimited pair such as BTCGBP requires a known crypto base.
            # The resolver recognizes those bases in their standard USD pair.
            if base and crypto_base(f"{base}-USD") == base:
                return True
    return False


def _completed_handoff(state, **configuration) -> Stage3PortfolioHandoff:
    receipt = read_stage3_result_handoff(state, **configuration)
    risk = state["risk_debate_state"]
    if risk.get(RECORD_KEY) is None or risk.get("latest_speaker") != "Judge":
        raise Stage3ContractError("PORTFOLIO_RESULT_NOT_COMPLETE", "Portfolio Approval")
    return receipt


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


@dataclass(frozen=True)
class PortfolioReviewResolution:
    """An explicit business disposition tied to one candidate and snapshot."""

    status: str
    binding: str
    reviewer: str
    reason: str


@dataclass(frozen=True)
class Stage3ApprovalOutcome:
    handoff: Stage3PortfolioHandoff
    portfolio_rating: str
    portfolio_action: str | None
    review_reasons: tuple[str, ...]
    review_binding: str | None
    approval: ApprovalResult

    def to_dict(self) -> dict[str, Any]:
        """Serialize decimal account amounts losslessly for reports and audit."""
        return _json_value(asdict(self))


def _unapproved(status: DecisionStatus, reason: str,
                snapshot: AccountSnapshot | None = None,
                rule: BaselineRule | None = None,
                action: str | None = None) -> ApprovalResult:
    return ApprovalResult(
        status=status, action=action, reference_quantity=None,
        approved_quantity=None, limits={}, binding_constraints=(), reason=reason,
        rule_version=rule.version if isinstance(rule, BaselineRule) else None,
        snapshot_id=snapshot.snapshot_id if isinstance(snapshot, AccountSnapshot) else None,
        input_record=None, account_after=None,
    )


def _validate_inputs(handoff: Stage3PortfolioHandoff, snapshot: AccountSnapshot,
                     rule: BaselineRule, limits: ApprovalLimits) -> None:
    if not isinstance(snapshot, AccountSnapshot):
        raise ValueError("A structured account and price snapshot is required")
    if not isinstance(rule, BaselineRule) or not isinstance(limits, ApprovalLimits):
        raise ValueError("An explicit sizing rule and approval limits are required")
    snapshot.validate()
    rule.validate()
    limits.validate()
    if handoff["asset_type"] != "stock":
        raise ValueError("The current integer-share approval engine supports stock inputs only")
    symbol = normalize_symbol(handoff["company_of_interest"])
    if not symbol or symbol.startswith("^") or "=" in symbol or _is_quoted_pair(symbol):
        raise ValueError("This instrument is not supported by the stock share engine")
    if normalize_symbol(snapshot.symbol) != symbol:
        raise ValueError("The account snapshot belongs to a different instrument")
    analysis_date = date.fromisoformat(handoff["trade_date"])
    if analysis_date.isoformat() != handoff["trade_date"]:
        raise ValueError("The analysis date must use the canonical date format")
    if analysis_date > date.fromisoformat(get_current_date()):
        raise ValueError("The analysis date cannot be in the future")
    price_at = snapshot.price_at
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].+)?", price_at):
        raise ValueError("The quote requires an explicit calendar date or zoned timestamp")
    if len(price_at) == 10:
        quote_date = date.fromisoformat(price_at)
    else:
        quote_time = datetime.fromisoformat(price_at.replace("Z", "+00:00"))
        if quote_time.tzinfo is None or quote_time.utcoffset() is None:
            raise ValueError("An intraday quote timestamp must include its timezone")
        if quote_time > datetime.now(UTC):
            raise ValueError("The quote timestamp cannot be in the future")
        quote_date = quote_time.astimezone(UTC).date()
    if quote_date != analysis_date:
        raise ValueError("The quote date does not match the analysis boundary")


def _binding(handoff: Stage3PortfolioHandoff, state: Mapping[str, Any],
             snapshot: AccountSnapshot, rule: BaselineRule,
             limits: ApprovalLimits, rating: str) -> str:
    value = {
        "handoff": handoff, "portfolio_rating": rating,
        "portfolio_decision": state.get("final_trade_decision"),
        "past_context": state.get("past_context", ""),
        "memory_note": state.get("memory_note", ""),
        "snapshot": asdict(snapshot), "rule": asdict(rule), "limits": asdict(limits),
    }
    encoded = json.dumps(_json_value(value), sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _portfolio_rating(state: Mapping[str, Any]) -> str:
    decision = state.get("final_trade_decision")
    declared = state.get("final_rating")
    if not isinstance(decision, str) or not decision.strip():
        raise ValueError("A completed Portfolio Manager decision is required")
    if declared is not None and not isinstance(declared, str):
        raise ValueError("The portfolio rating must be a string")
    parsed = extract_pm_rating(decision)
    if parsed is None:
        raise ValueError("The portfolio decision has no supported rating")
    if declared is not None and declared.strip().casefold() != parsed.casefold():
        raise ValueError("The portfolio rating conflicts with its decision text")
    if parsed not in RATING_ACTIONS:
        raise ValueError("The portfolio decision has no supported rating")
    return parsed


def stage3_review_binding(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    snapshot: AccountSnapshot, rule: BaselineRule, limits: ApprovalLimits,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> str:
    """Identify the exact evidence a separate review process must assess."""
    handoff = _completed_handoff(
        state, round_limit=round_limit, voting_enabled=voting_enabled,
        weights=weights, evidence_policy=evidence_policy,
    )
    _validate_inputs(handoff, snapshot, rule, limits)
    rating = _portfolio_rating(state)
    return _binding(handoff, state, snapshot, rule, limits, rating)


def approve_stage3_candidate(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    snapshot: AccountSnapshot | None, rule: BaselineRule | None,
    limits: ApprovalLimits | None, review: PortfolioReviewResolution | None = None,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> Stage3ApprovalOutcome:
    """Validate the completed handoff and call Stage 4 with an explicit review.

    Invalid Stage 3 evidence raises its original contract error. Invalid
    account, price or review inputs produce a blocked or review-required
    approval without a quantity or account update. This is simulation, not a
    broker execution or an atomic write to an external account.
    """
    handoff = _completed_handoff(
        state, round_limit=round_limit, voting_enabled=voting_enabled,
        weights=weights, evidence_policy=evidence_policy,
    )
    rating = "REVIEW"
    action = None
    reasons = list(handoff["review_reasons"])
    binding = None

    def result(approval: ApprovalResult) -> Stage3ApprovalOutcome:
        record_reliability("portfolio_approval", status=approval.status.value)
        return Stage3ApprovalOutcome(handoff, rating, action, tuple(reasons), binding, approval)

    try:
        rating = _portfolio_rating(state)
        action = RATING_ACTIONS[rating]
    except ValueError as exc:
        reasons.append("portfolio_decision_unresolved")
        malformed = (
            state.get("final_rating") is not None
            and not isinstance(state["final_rating"], str)
        ) or (
            state.get("final_trade_decision") is not None
            and not isinstance(state["final_trade_decision"], str)
        )
        status = DecisionStatus.BLOCKED if malformed else DecisionStatus.REVIEW_REQUIRED
        return result(_unapproved(status, str(exc)))
    if action != handoff["trader_action"].upper():
        reasons.append("portfolio_direction_changed")
    try:
        _validate_inputs(handoff, snapshot, rule, limits)
        binding = _binding(handoff, state, snapshot, rule, limits, rating)
    except (ValueError, TypeError, DecimalException, OverflowError) as exc:
        return result(_unapproved(DecisionStatus.BLOCKED, str(exc)))
    review_status = "NOT_REQUIRED"
    if review is not None:
        if (not isinstance(review, PortfolioReviewResolution)
                or not isinstance(review.status, str)
                or review.status not in {"CLEARED", "PENDING", "REJECTED"}
                or not isinstance(review.binding, str)
                or not isinstance(review.reviewer, str) or not review.reviewer.strip()
                or not isinstance(review.reason, str) or not review.reason.strip()):
            return result(_unapproved(DecisionStatus.BLOCKED,
                                      "The review record is incomplete", snapshot, rule, action))
        if review.binding != binding:
            return result(_unapproved(DecisionStatus.REVIEW_REQUIRED,
                                      "The review belongs to different evidence or account inputs",
                                      snapshot, rule, action))
        if review.status == "REJECTED":
            return result(_unapproved(DecisionStatus.BLOCKED,
                                      "Business review rejected the candidate",
                                      snapshot, rule, action))
        review_status = review.status
    elif reasons or handoff["requires_portfolio_review"]:
        review_status = "PENDING"
    approval = approve(direction=action, snapshot=snapshot, rule=rule,
                       limits=limits, review_status=review_status)
    return result(approval)
