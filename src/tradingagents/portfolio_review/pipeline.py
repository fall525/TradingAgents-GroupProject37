"""Stage 3 receiving and Portfolio Manager approval integration."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from .account import AccountApplyResult, AccountStore
from .approval import (
    AccountSnapshot,
    ApprovalLimits,
    ApprovalResult,
    BaselineRule,
    DecisionStatus,
    approve,
)
from .handoff import HandoffError, Stage3Handoff, _integrated_state, _stage3_options

_RATING_ACTIONS = {
    "BUY": "BUY",
    "OVERWEIGHT": "BUY",
    "HOLD": "HOLD",
    "UNDERWEIGHT": "SELL",
    "SELL": "SELL",
}
_RATING_LINE = re.compile(
    r"\brating\**\s*:\s*\**(buy|overweight|hold|underweight|sell)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PortfolioReviewOutcome:
    handoff: Stage3Handoff
    portfolio_rating: str | None
    portfolio_action: str | None
    review_reasons: tuple[str, ...]
    approval: ApprovalResult
    account_apply: AccountApplyResult | None = None
    review_binding: str | None = None


def _rating(state: dict[str, Any]) -> str | None:
    value = state.get("final_rating")
    if isinstance(value, str) and value.strip().upper() in _RATING_ACTIONS:
        return value.strip().upper()
    decision = state.get("final_trade_decision")
    if not isinstance(decision, str):
        return None
    match = _RATING_LINE.search(decision)
    return match.group(1).upper() if match else None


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


def _quote_date(value: str) -> date:
    if not isinstance(value, str) or not value:
        raise ValueError("price_at is required")
    if len(value) == 10:
        return date.fromisoformat(value)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("intraday price_at requires a timezone")
    return parsed.astimezone(UTC).date()


def approve_portfolio_state(
    state: dict[str, Any],
    snapshot: AccountSnapshot,
    rule: BaselineRule,
    limits: ApprovalLimits,
    *,
    review_status: str | None = None,
    account_store: AccountStore | None = None,
    stage3_config: Mapping[str, Any] | None = None,
    review=None,
) -> PortfolioReviewOutcome:
    """Validate the Stage 3 receipt, apply the PM direction and persist safely."""
    if not isinstance(state, Mapping):
        raise HandoffError("Agent state must be a mapping")
    if stage3_config is not None or _integrated_state(state):
        from tradingagents.agents.stage3_approval import approve_stage3_candidate

        options = _stage3_options(stage3_config)
        if review_status is not None:
            raise HandoffError("Integrated approval requires a bound review record, not review_status")
        result = approve_stage3_candidate(
            state, **options, snapshot=snapshot, rule=rule, limits=limits, review=review,
        )
        handoff = Stage3Handoff._from_receipt(result.handoff, state["risk_debate_state"]["history"])
        applied = None
        if account_store is not None and result.approval.status is DecisionStatus.APPROVED:
            applied = account_store.apply(snapshot, result.approval)
        return PortfolioReviewOutcome(
            handoff=handoff,
            portfolio_rating=result.portfolio_rating.upper(),
            portfolio_action=result.portfolio_action,
            review_reasons=result.review_reasons,
            approval=result.approval,
            account_apply=applied,
            review_binding=result.review_binding,
        )
    if review is not None:
        raise HandoffError("A bound review requires saved Stage 3 configuration")
    handoff = Stage3Handoff.from_state(state)
    rating = _rating(state)
    reasons = list(handoff.review_reasons)
    action = _RATING_ACTIONS.get(rating) if rating else None
    if snapshot.symbol.strip().upper() != handoff.symbol.strip().upper():
        reasons.append("snapshot_symbol_mismatch")
    try:
        quote_matches = _quote_date(snapshot.price_at) == date.fromisoformat(handoff.trade_date)
    except ValueError:
        quote_matches = False
    if not quote_matches:
        reasons.append("snapshot_date_mismatch")
    if action is None:
        approval = _blocked("Portfolio Manager decision has no supported rating")
        return PortfolioReviewOutcome(handoff, rating, None, tuple(reasons), approval)
    if action != handoff.direction:
        reasons.append("portfolio_direction_changed")
    if "snapshot_symbol_mismatch" in reasons or "snapshot_date_mismatch" in reasons:
        approval = _blocked("account or quote snapshot does not match Stage 3 handoff")
        return PortfolioReviewOutcome(
            handoff, rating, action, tuple(dict.fromkeys(reasons)), approval
        )
    status = review_status or ("PENDING" if reasons else "NOT_REQUIRED")
    approval = approve(
        direction=action,
        snapshot=snapshot,
        rule=rule,
        limits=limits,
        review_status=status,
    )
    applied = None
    if account_store is not None and approval.status is DecisionStatus.APPROVED:
        applied = account_store.apply(snapshot, approval)
    return PortfolioReviewOutcome(handoff, rating, action, tuple(dict.fromkeys(reasons)), approval, applied)
