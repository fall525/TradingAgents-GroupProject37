"""Validate the committed Stage 3 receiving boundary without granting execution.

The receipt is an independent view of an already committed handoff. It adds no
shared-state channel, account input, quantity or model request.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from copy import deepcopy
from functools import wraps
from typing import Any, Literal, TypedDict

from tradingagents.agents.stage3_guard import (
    Stage3ContractError,
    Stage3Guard,
    parse_trader_action,
)
from tradingagents.agents.stage3_voting import Stage3Voting, validate_weights

RECEIPT_VERSION = "stage3.portfolio_handoff.v1"
RECORD_VERSION = "stage3.portfolio_record.v1"
RECORD_KEY = "stage3_handoff"


def _same_json(left: Any, right: Any) -> bool:
    try:
        return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
            right, sort_keys=True, allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError):
        return False


class PortfolioHandoffFingerprints(TypedDict):
    input: str
    proposal: str
    risk: str
    quality: str
    vote_seal: str | None


class Stage3PortfolioHandoff(TypedDict):
    contract_version: str
    stage3_status: Literal["READY"]
    voting_enabled: bool
    company_of_interest: str
    trade_date: str
    asset_type: str
    trader_investment_plan: str
    trader_action: Literal["Buy", "Hold", "Sell"]
    initial_trader_plan: str
    initial_trader_action: Literal["Buy", "Hold", "Sell"]
    requires_portfolio_review: bool
    review_reasons: list[str]
    quality_status: dict[str, str]
    quantity_owner: Literal["stage4"]
    original_quantity_available: Literal[False]
    execution_authorized: Literal[False]
    fingerprints: PortfolioHandoffFingerprints


def read_stage3_portfolio_handoff(
    state: Mapping[str, Any],
    *,
    round_limit: int,
    voting_enabled: bool,
    weights: dict[str, int] | None = None,
    evidence_policy: str = "compatible",
) -> Stage3PortfolioHandoff:
    """Read a READY receipt using trusted saved configuration, without mutation.

    A missing vote cannot select the no-vote route. Consistency checks do not
    authenticate a caller that replaces both state and configuration. Required
    portfolio review remains independent of processing completion.
    """
    actor = "Portfolio Receiver"
    if type(voting_enabled) is not bool:
        raise Stage3ContractError("PORTFOLIO_VOTING_MODE_INVALID", actor)
    if not isinstance(state, Mapping):
        raise Stage3ContractError("INPUT_STATE_INVALID", actor)
    control = state.get("stage3_control")
    if not isinstance(control, dict) or control.get("status") != "READY":
        raise Stage3ContractError("PORTFOLIO_HANDOFF_NOT_READY", actor)
    guard = Stage3Guard(round_limit)
    if voting_enabled:
        Stage3Voting(guard, None, weights, evidence_policy).handoff(state)
        vote = state["stage3_vote"]
        initial_plan = vote["initial_trader_plan"]
        requires_review = vote["requires_portfolio_review"]
        vote_seal = vote["seal"]
    else:
        if state.get("stage3_vote") is not None:
            raise Stage3ContractError("PORTFOLIO_VOTING_MODE_MISMATCH", actor)
        guard.handoff(state)
        initial_plan = state["trader_investment_plan"]
        requires_review = any(value != "ok" for value in control["quality_status"].values())
        vote_seal = None
    initial_action = parse_trader_action(initial_plan)
    action = control["trader_action"]
    reasons = []
    if initial_action != action:
        reasons.append("direction_changed")
    if any(value != "ok" for value in control["quality_status"].values()):
        reasons.append("evidence_quality")
    return {
        "contract_version": RECEIPT_VERSION,
        "stage3_status": "READY",
        "voting_enabled": voting_enabled,
        "company_of_interest": state["company_of_interest"],
        "trade_date": state["trade_date"],
        "asset_type": state.get("asset_type", "stock"),
        "trader_investment_plan": state["trader_investment_plan"],
        "trader_action": action,
        "initial_trader_plan": initial_plan,
        "initial_trader_action": initial_action,
        "requires_portfolio_review": requires_review,
        "review_reasons": reasons,
        "quality_status": dict(control["quality_status"]),
        "quantity_owner": "stage4",
        "original_quantity_available": False,
        "execution_authorized": False,
        "fingerprints": {
            "input": control["input_fingerprint"],
            "proposal": control["proposal_fingerprint"],
            "risk": control["risk_fingerprint"],
            "quality": control["quality_fingerprint"],
            "vote_seal": vote_seal,
        },
    }


def wrap_portfolio_receiver(
    node: Callable,
    *,
    round_limit: int,
    voting_enabled: bool,
    weights: dict[str, int] | None = None,
    evidence_policy: str = "compatible",
    preserve_handoff: bool = False,
) -> Callable:
    """Validate entry while preserving the receiver's output and exceptions."""
    if type(voting_enabled) is not bool:
        raise Stage3ContractError("PORTFOLIO_VOTING_MODE_INVALID", "Portfolio Receiver")
    if type(preserve_handoff) is not bool:
        raise Stage3ContractError("PORTFOLIO_RECORD_MODE_INVALID", "Portfolio Receiver")
    saved_weights = validate_weights(weights) if voting_enabled else None

    @wraps(node)
    def receive(state):
        receipt = read_stage3_portfolio_handoff(
            state, round_limit=round_limit, voting_enabled=voting_enabled,
            weights=saved_weights, evidence_policy=evidence_policy,
        )
        risk_snapshot = deepcopy(state["risk_debate_state"]) if preserve_handoff else None
        node_state = deepcopy(dict(state)) if preserve_handoff else state
        update = node(node_state)
        if not preserve_handoff:
            return update
        if not isinstance(update, dict):
            raise Stage3ContractError("PORTFOLIO_UPDATE_INVALID", "Portfolio Receiver")
        final_risk = update.get("risk_debate_state", state["risk_debate_state"])
        if not isinstance(final_risk, dict):
            raise Stage3ContractError("PORTFOLIO_RISK_UPDATE_INVALID", "Portfolio Receiver")
        for name, value in risk_snapshot.items():
            if name != "latest_speaker" and not _same_json(final_risk.get(name), value):
                raise Stage3ContractError("PORTFOLIO_RISK_HISTORY_CHANGED", "Portfolio Receiver")
        # Validate protected inputs again, while retaining the original risk
        # boundary. The manager may change its own decision and speaker only.
        protected = {**node_state, **update, "risk_debate_state": risk_snapshot}
        checked = read_stage3_portfolio_handoff(
            protected, round_limit=round_limit, voting_enabled=voting_enabled,
            weights=saved_weights, evidence_policy=evidence_policy,
        )
        if checked != receipt:
            raise Stage3ContractError("PORTFOLIO_PROTECTED_INPUT_CHANGED", "Portfolio Receiver")
        return {**update, "risk_debate_state": {
            **deepcopy(final_risk),
            RECORD_KEY: {"contract_version": RECORD_VERSION,
                         "receipt": deepcopy(receipt), "risk_snapshot": risk_snapshot},
        }}

    return receive


def read_stage3_result_handoff(
    state: Mapping[str, Any],
    *,
    round_limit: int,
    voting_enabled: bool,
    weights: dict[str, int] | None = None,
    evidence_policy: str = "compatible",
) -> Stage3PortfolioHandoff:
    """Read pre-manager state or revalidate the saved post-manager boundary.

    The original reader remains strict about its pre-manager input. A completed
    graph keeps a separate record inside the already existing risk dictionary.
    This record is not supplied to the model and adds no state channel or node.
    Caller-owned state and configuration still need a trusted storage boundary.
    """
    actor = "Portfolio Receiver"
    if not isinstance(state, Mapping):
        raise Stage3ContractError("INPUT_STATE_INVALID", actor)
    risk = state.get("risk_debate_state")
    if not isinstance(risk, dict):
        raise Stage3ContractError("RISK_STATE_INVALID", actor)
    record = risk.get(RECORD_KEY)
    if record is None:
        if risk.get("latest_speaker") == "Judge":
            raise Stage3ContractError("PORTFOLIO_HANDOFF_RECORD_MISSING", actor)
        return read_stage3_portfolio_handoff(
            state, round_limit=round_limit, voting_enabled=voting_enabled,
            weights=weights, evidence_policy=evidence_policy,
        )
    if (not isinstance(record, dict)
            or set(record) != {"contract_version", "receipt", "risk_snapshot"}
            or record["contract_version"] != RECORD_VERSION
            or not isinstance(record["risk_snapshot"], dict)):
        raise Stage3ContractError("PORTFOLIO_HANDOFF_RECORD_INVALID", actor)
    original_risk = record["risk_snapshot"]
    for name, value in original_risk.items():
        if name != "latest_speaker" and (name not in risk or not _same_json(risk[name], value)):
            raise Stage3ContractError("PORTFOLIO_RISK_HISTORY_CHANGED", actor)
    if risk.get("latest_speaker") != "Judge":
        raise Stage3ContractError("PORTFOLIO_RESULT_NOT_COMPLETE", actor)
    receipt = read_stage3_portfolio_handoff(
        {**state, "risk_debate_state": original_risk}, round_limit=round_limit,
        voting_enabled=voting_enabled, weights=weights, evidence_policy=evidence_policy,
    )
    if not _same_json(receipt, record["receipt"]):
        raise Stage3ContractError("PORTFOLIO_HANDOFF_RECORD_CHANGED", actor)
    return deepcopy(receipt)
