"""Validate the Trader and sequential risk debate before the portfolio handoff.

This module uses no model, broker, data vendor or network client. It preserves
the existing prose fields and rejects an incomplete or inconsistent handoff.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from collections.abc import Callable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal, TypedDict

_QUALITY_SPEC = importlib.util.spec_from_file_location(
    "stage3_quality_adapter", Path(__file__).with_name("stage3_quality.py")
)
_QUALITY = importlib.util.module_from_spec(_QUALITY_SPEC)
_QUALITY_SPEC.loader.exec_module(_QUALITY)


ROLES = ("Aggressive", "Conservative", "Neutral")
CONTRACT_VERSION = "stage3.control.v6"
REPORT_FIELDS = (
    "market_report", "sentiment_report", "news_report", "fundamentals_report",
)
RISK_TEXT_FIELDS = (
    "aggressive_history", "conservative_history", "neutral_history", "history",
    "latest_speaker", "current_aggressive_response",
    "current_conservative_response", "current_neutral_response",
)
CONTROL_KEYS = frozenset({
    "contract_version", "status", "round_limit", "trader_action", "turn_roles",
    "input_fingerprint", "proposal_fingerprint", "risk_fingerprint",
    "quality_fingerprint", "quality_status",
})


class Stage3ControlState(TypedDict):
    contract_version: str
    status: Literal["IN_PROGRESS", "READY"]
    round_limit: int
    trader_action: Literal["Buy", "Hold", "Sell"]
    turn_roles: list[str]
    input_fingerprint: str
    proposal_fingerprint: str
    risk_fingerprint: str
    quality_fingerprint: str
    quality_status: dict[str, str]


class Stage3ContractError(RuntimeError):
    """A review condition. REVIEW describes processing, not a Hold decision."""

    status = "REVIEW"

    def __init__(self, code: str, actor: str):
        self.code = code
        self.actor = actor
        super().__init__(f"{actor}: {code}")


def _fail(code: str, actor: str) -> None:
    raise Stage3ContractError(code, actor)


def _fingerprint(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_trader_action(text: str) -> str:
    """Read explicit action lines without searching words inside the reasoning."""
    if not isinstance(text, str) or not text.strip():
        _fail("TRADER_PLAN_EMPTY", "Trader")
    # Bold labels may put the colon inside or outside the emphasis markers.
    lines = [line.strip().replace("**", "") for line in text.splitlines() if line.strip()]
    actions = set()
    bare = re.fullmatch(r"Buy|Hold|Sell", lines[0], re.IGNORECASE)
    if bare:
        actions.add(bare.group().title())
    for line in lines:
        match = re.fullmatch(
            r"(?:(?:[-*+•]|[0-9]{1,9}[.)])\s+)?(?:Action|FINAL TRANSACTION PROPOSAL)\s*:\s*(.*)",
            line, re.IGNORECASE,
        )
        if match:
            value = match.group(1).strip()
            if re.fullmatch(r"Buy|Hold|Sell", value, re.IGNORECASE) is None:
                _fail("TRADER_ACTION_INVALID", "Trader")
            actions.add(value.title())
    if len(actions) != 1:
        _fail("TRADER_ACTION_INVALID", "Trader")
    return actions.pop()


class Stage3Guard:
    """Wrap existing nodes and check the complete debate at its exit."""

    def __init__(self, round_limit: int):
        if type(round_limit) is not int or round_limit <= 0:
            _fail("ROUND_LIMIT_INVALID", "Stage 3")
        self.round_limit = round_limit
        self.turn_limit = len(ROLES) * round_limit

    def _inputs(self, state: Mapping[str, Any]) -> dict[str, str]:
        if not isinstance(state, Mapping):
            _fail("INPUT_STATE_INVALID", "Stage 3")
        required = ("company_of_interest", "trade_date", "investment_plan", *REPORT_FIELDS)
        for key in required:
            if key not in state or not isinstance(state[key], str):
                _fail("INPUT_FIELD_INVALID", "Stage 3")
        for key in ("company_of_interest", "trade_date", "investment_plan"):
            if not state[key].strip():
                _fail("INPUT_FIELD_EMPTY", "Stage 3")
        values = {key: state[key] for key in required}
        for key, default in (("asset_type", "stock"), ("instrument_context", ""),
                             ("portfolio_context", "")):
            value = state.get(key, default)
            if not isinstance(value, str):
                _fail("INPUT_FIELD_INVALID", "Stage 3")
            values[key] = value
        if values["asset_type"] not in ("stock", "crypto"):
            _fail("ASSET_TYPE_INVALID", "Stage 3")
        return values

    def _risk(self, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or set(value) != {*RISK_TEXT_FIELDS, "count"}:
            _fail("RISK_STATE_INVALID", "Stage 3")
        if any(not isinstance(value[key], str) for key in RISK_TEXT_FIELDS):
            _fail("RISK_STATE_INVALID", "Stage 3")
        if type(value["count"]) is not int or value["count"] < 0:
            _fail("RISK_COUNT_INVALID", "Stage 3")
        if value["latest_speaker"] not in ("", *ROLES):
            _fail("RISK_SPEAKER_INVALID", "Stage 3")
        return value

    def _control(self, state: Mapping[str, Any]) -> tuple[dict, dict]:
        inputs = self._inputs(state)
        risk = self._risk(state.get("risk_debate_state"))
        control = state.get("stage3_control")
        if not isinstance(control, dict) or set(control) != CONTROL_KEYS:
            _fail("CONTROL_STATE_INVALID", "Stage 3")
        if control["contract_version"] != CONTRACT_VERSION:
            _fail("CONTROL_VERSION_INVALID", "Stage 3")
        if (type(control["round_limit"]) is not int
                or control["round_limit"] != self.round_limit):
            _fail("CONTROL_ROUND_LIMIT_CHANGED", "Stage 3")
        if control["status"] not in ("IN_PROGRESS", "READY"):
            _fail("CONTROL_STATUS_INVALID", "Stage 3")
        turns = control["turn_roles"]
        if not isinstance(turns, list) or len(turns) != risk["count"]:
            _fail("TURN_RECORD_INVALID", "Stage 3")
        if any(role != ROLES[index % len(ROLES)] for index, role in enumerate(turns)):
            _fail("TURN_ORDER_INVALID", "Stage 3")
        if risk["count"] > self.turn_limit:
            _fail("TURN_LIMIT_EXCEEDED", "Stage 3")
        expected_speaker = turns[-1] if turns else ""
        if risk["latest_speaker"] != expected_speaker:
            _fail("TURN_RECORD_INVALID", "Stage 3")
        if control["input_fingerprint"] != _fingerprint(inputs):
            _fail("INPUT_CHANGED", "Stage 3")
        if control["quality_fingerprint"] != _QUALITY.quality_fingerprint(state):
            _fail("ANALYST_QUALITY_CHANGED", "Stage 3")
        if control["quality_status"] != _QUALITY.quality_statuses(state):
            _fail("QUALITY_STATUS_INVALID", "Stage 3")
        plan = state.get("trader_investment_plan")
        action = parse_trader_action(plan)
        if control["proposal_fingerprint"] != _fingerprint(plan):
            _fail("TRADER_PLAN_CHANGED", "Stage 3")
        if control["trader_action"] != action:
            _fail("TRADER_ACTION_CHANGED", "Stage 3")
        if control["risk_fingerprint"] != _fingerprint(risk):
            _fail("RISK_STATE_CHANGED", "Stage 3")
        return control, risk

    @staticmethod
    def _invoke(node: Callable, state: Mapping, actor: str) -> dict:
        # Keep provider exceptions intact for existing recovery handlers.
        result = node(deepcopy(dict(state)))
        if not isinstance(result, dict):
            _fail("NODE_UPDATE_INVALID", actor)
        return result

    def wrap_trader(self, node: Callable) -> Callable:
        def trader(state):
            inputs = self._inputs(state)
            risk = self._risk(state.get("risk_debate_state"))
            if risk["count"] or any(risk[key] for key in RISK_TEXT_FIELDS):
                _fail("FRESH_RISK_STATE_REQUIRED", "Trader")
            if state.get("stage3_vote") is not None:
                _fail("FRESH_VOTE_STATE_REQUIRED", "Trader")
            if state.get("stage3_control") is not None:
                _fail("FRESH_CONTROL_STATE_REQUIRED", "Trader")
            update = self._invoke(node, state, "Trader")
            if set(update) != {"messages", "trader_investment_plan"}:
                _fail("TRADER_UPDATE_INVALID", "Trader")
            plan = update["trader_investment_plan"]
            action = parse_trader_action(plan)
            messages = update["messages"]
            if (not isinstance(messages, list) or len(messages) != 1
                    or getattr(messages[0], "content", None) != plan):
                _fail("TRADER_MESSAGES_INVALID", "Trader")
            control: Stage3ControlState = {
                "contract_version": CONTRACT_VERSION,
                "status": "IN_PROGRESS",
                "round_limit": self.round_limit,
                "trader_action": action,
                "turn_roles": [],
                "input_fingerprint": _fingerprint(inputs),
                "proposal_fingerprint": _fingerprint(plan),
                "risk_fingerprint": _fingerprint(risk),
                "quality_fingerprint": _QUALITY.quality_fingerprint(state),
                "quality_status": _QUALITY.quality_statuses(state),
            }
            return {**update, "stage3_control": control}

        return trader

    def wrap_risk(self, node: Callable, role: str) -> Callable:
        if role not in ROLES:
            _fail("ROLE_INVALID", "Stage 3")

        def risk_analyst(state):
            control, old = self._control(state)
            if control["status"] == "READY":
                _fail("HANDOFF_ALREADY_COMPLETE", role)
            if old["count"] >= self.turn_limit:
                _fail("TURN_LIMIT_REACHED", role)
            if role != ROLES[old["count"] % len(ROLES)]:
                _fail("TURN_ORDER_INVALID", role)
            update = self._invoke(node, state, role)
            if set(update) != {"risk_debate_state"}:
                _fail("RISK_UPDATE_INVALID", role)
            new = self._risk(update["risk_debate_state"])
            key = role.lower()
            argument = new[f"current_{key}_response"]
            prefix = f"{role} Analyst: "
            if not argument.startswith(prefix) or not argument[len(prefix):].strip():
                _fail("RISK_ARGUMENT_EMPTY_OR_INVALID", role)
            if new["count"] != old["count"] + 1 or new["latest_speaker"] != role:
                _fail("RISK_TURN_INVALID", role)
            expected = deepcopy(old)
            expected.update({
                "count": old["count"] + 1,
                "latest_speaker": role,
                "history": old["history"] + "\n" + argument,
                f"{key}_history": old[f"{key}_history"] + "\n" + argument,
                f"current_{key}_response": argument,
            })
            if new != expected:
                _fail("RISK_HISTORY_UPDATE_INVALID", role)
            next_control = {
                **control,
                "turn_roles": [*control["turn_roles"], role],
                "risk_fingerprint": _fingerprint(new),
            }
            return {**update, "stage3_control": next_control}

        return risk_analyst

    def handoff(self, state) -> dict:
        control, risk = self._control(state)
        if risk["count"] != self.turn_limit:
            _fail("RISK_DEBATE_INCOMPLETE", "Stage 3 Handoff")
        for role in ROLES:
            if not risk[f"{role.lower()}_history"].strip():
                _fail("RISK_ROLE_MISSING", "Stage 3 Handoff")
        return {"stage3_control": {**control, "status": "READY"}}
