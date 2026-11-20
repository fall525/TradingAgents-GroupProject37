"""Deterministic Stage 3 contract tests runnable with unittest or pytest."""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

# Loading this standard-library-only module by path also permits standalone
# checks before the project's model and vendor dependencies are installed.
_PATH = Path(__file__).resolve().parents[2] / "src/tradingagents/agents/stage3_guard.py"
_SPEC = importlib.util.spec_from_file_location("stage3_guard_under_test", _PATH)
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)
Stage3Guard = _MODULE.Stage3Guard
Stage3ContractError = _MODULE.Stage3ContractError
ROLES = _MODULE.ROLES
parse_trader_action = _MODULE.parse_trader_action


def initial_state():
    return {
        "company_of_interest": "SYMBOL",
        "asset_type": "stock",
        "instrument_context": "Instrument identity supplied by the caller",
        "trade_date": "AS_OF",
        "investment_plan": "Research plan supplied by the research manager",
        "market_report": "Market evidence supplied upstream",
        "sentiment_report": "",
        "news_report": "",
        "fundamentals_report": "",
        "portfolio_context": "",
        "risk_debate_state": {**dict.fromkeys(_MODULE.RISK_TEXT_FIELDS, ""), "count": 0},
    }


def trader_node(state):
    plan = "**Action**: Buy\n\n**Reasoning**: Current supplied evidence supports this direction"
    return {"trader_investment_plan": plan, "messages": [SimpleNamespace(content=plan)]}


def risk_node(role, body="Argument based on the supplied evidence"):
    def node(state):
        risk = deepcopy(state["risk_debate_state"])
        argument = f"{role} Analyst: {body}"
        risk.update({
            "history": risk["history"] + "\n" + argument,
            f"{role.lower()}_history": risk[f"{role.lower()}_history"] + "\n" + argument,
            f"current_{role.lower()}_response": argument,
            "latest_speaker": role,
            "count": risk["count"] + 1,
        })
        return {"risk_debate_state": risk}

    return node


def apply_update(state, update):
    # Messages have a LangGraph reducer in the real workflow. These tests check
    # the other state fields, not the framework's message accumulation.
    state.update(update)
    return state


def enter(guard):
    state = initial_state()
    return apply_update(state, guard.wrap_trader(trader_node)(state))


def finish(guard):
    state = enter(guard)
    for index in range(guard.turn_limit):
        role = ROLES[index % len(ROLES)]
        apply_update(state, guard.wrap_risk(risk_node(role), role)(state))
    return state


class Stage3ContractTests(unittest.TestCase):
    def setUp(self):
        self.guard = Stage3Guard(1)

    def assert_code(self, code, function, *args):
        with self.assertRaises(Stage3ContractError) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.status, "REVIEW")

    def test_positive_round_limit_is_required(self):
        for value in (0, -1, True, False, "1", None):
            with self.subTest(value=value):
                self.assert_code("ROUND_LIMIT_INVALID", Stage3Guard, value)

    def test_trader_preserves_the_original_state(self):
        state = initial_state()
        before = deepcopy(state)
        result = self.guard.wrap_trader(trader_node)(state)
        self.assertEqual(state, before)
        self.assertEqual(result["stage3_control"]["trader_action"], "Buy")
        self.assertNotIn("risk_debate_state", result)

    def test_missing_input_is_rejected_before_model_call(self):
        state = initial_state()
        del state["investment_plan"]
        self.assert_code("INPUT_FIELD_INVALID", self.guard.wrap_trader(trader_node), state)

    def test_empty_research_plan_is_rejected(self):
        state = initial_state()
        state["investment_plan"] = " "
        self.assert_code("INPUT_FIELD_EMPTY", self.guard.wrap_trader(trader_node), state)

    def test_null_report_is_not_the_same_as_empty_report(self):
        state = initial_state()
        state["market_report"] = None
        self.assert_code("INPUT_FIELD_INVALID", self.guard.wrap_trader(trader_node), state)

    def test_unselected_reports_and_missing_portfolio_are_allowed(self):
        state = initial_state()
        for key in _MODULE.REPORT_FIELDS:
            state[key] = ""
        del state["portfolio_context"]
        result = self.guard.wrap_trader(trader_node)(state)
        self.assertEqual(result["stage3_control"]["status"], "IN_PROGRESS")

    def test_invalid_asset_type_is_rejected(self):
        state = initial_state()
        state["asset_type"] = "unknown"
        self.assert_code("ASSET_TYPE_INVALID", self.guard.wrap_trader(trader_node), state)

    def test_reused_risk_state_is_rejected(self):
        state = initial_state()
        state["risk_debate_state"]["history"] = "Earlier run"
        self.assert_code("FRESH_RISK_STATE_REQUIRED", self.guard.wrap_trader(trader_node), state)

    def test_existing_control_is_not_silently_reset(self):
        state = initial_state()
        state["stage3_control"] = {}
        self.assert_code("FRESH_CONTROL_STATE_REQUIRED", self.guard.wrap_trader(trader_node), state)

    def test_incomplete_risk_dictionary_is_rejected(self):
        state = initial_state()
        del state["risk_debate_state"]["neutral_history"]
        self.assert_code("RISK_STATE_INVALID", self.guard.wrap_trader(trader_node), state)

    def test_boolean_counter_is_rejected(self):
        state = initial_state()
        state["risk_debate_state"]["count"] = False
        self.assert_code("RISK_COUNT_INVALID", self.guard.wrap_trader(trader_node), state)

    def test_empty_trader_result_is_rejected(self):
        def empty(state):
            return {"trader_investment_plan": "", "messages": []}
        self.assert_code("TRADER_PLAN_EMPTY", self.guard.wrap_trader(empty), initial_state())

    def test_unknown_action_is_rejected(self):
        self.assert_code("TRADER_ACTION_INVALID", parse_trader_action, "**Action**: Overweight")

    def test_action_words_in_reasoning_are_not_decisions(self):
        self.assert_code("TRADER_ACTION_INVALID", parse_trader_action, "Reasons to Buy and Sell exist")

    def test_conflicting_action_markers_are_rejected(self):
        text = "**Action**: Buy\nFINAL TRANSACTION PROPOSAL: **SELL**"
        self.assert_code("TRADER_ACTION_INVALID", parse_trader_action, text)

    def test_existing_renderer_and_bare_actions_are_supported(self):
        for text in ("Buy\nRationale", "**Action**: Buy",
                     "Report\nFINAL TRANSACTION PROPOSAL: **BUY**"):
            with self.subTest(text=text):
                self.assertEqual(parse_trader_action(text), "Buy")

    def test_trader_cannot_write_the_final_decision(self):
        def bad(state):
            return {**trader_node(state), "final_trade_decision": "Buy"}
        self.assert_code("TRADER_UPDATE_INVALID", self.guard.wrap_trader(bad), initial_state())

    def test_message_and_plan_must_agree(self):
        def bad(state):
            result = trader_node(state)
            result["messages"] = [SimpleNamespace(content="Different text")]
            return result
        self.assert_code("TRADER_MESSAGES_INVALID", self.guard.wrap_trader(bad), initial_state())

    def test_model_failure_preserves_existing_exception_contract(self):
        def failed(state):
            raise RuntimeError("provider failed")
        with self.assertRaisesRegex(RuntimeError, "provider failed") as caught:
            self.guard.wrap_trader(failed)(initial_state())
        self.assertNotIsInstance(caught.exception, Stage3ContractError)

    def test_complete_debate_reaches_ready_without_a_final_trade(self):
        state = finish(self.guard)
        update = self.guard.handoff(state)
        self.assertEqual(update["stage3_control"]["status"], "READY")
        self.assertEqual(state["risk_debate_state"]["count"], len(ROLES))
        self.assertNotIn("final_rating", state)
        self.assertNotIn("final_trade_decision", update)

    def test_multiple_rounds_preserve_the_full_order(self):
        guard = Stage3Guard(2)
        state = finish(guard)
        self.assertEqual(state["stage3_control"]["turn_roles"], list(ROLES) * 2)
        self.assertEqual(guard.handoff(state)["stage3_control"]["status"], "READY")

    def test_missing_risk_role_prevents_handoff(self):
        state = enter(self.guard)
        apply_update(state, self.guard.wrap_risk(risk_node("Aggressive"), "Aggressive")(state))
        self.assert_code("RISK_DEBATE_INCOMPLETE", self.guard.handoff, state)

    def test_role_order_is_enforced(self):
        state = enter(self.guard)
        self.assert_code("TURN_ORDER_INVALID", self.guard.wrap_risk(risk_node("Neutral"), "Neutral"), state)

    def test_unknown_role_is_rejected_at_wrapper_creation(self):
        self.assert_code("ROLE_INVALID", self.guard.wrap_risk, risk_node("Other"), "Other")

    def test_blank_speech_is_rejected_without_mutating_input(self):
        state = enter(self.guard)
        before = deepcopy(state)
        self.assert_code("RISK_ARGUMENT_EMPTY_OR_INVALID",
                         self.guard.wrap_risk(risk_node("Aggressive", " "), "Aggressive"), state)
        self.assertEqual(state, before)

    def test_counter_cannot_skip_a_turn(self):
        def bad(state):
            update = risk_node("Aggressive")(state)
            update["risk_debate_state"]["count"] += 1
            return update
        self.assert_code("RISK_TURN_INVALID", self.guard.wrap_risk(bad, "Aggressive"), enter(self.guard))

    def test_one_analyst_cannot_change_another_analysts_history(self):
        def bad(state):
            update = risk_node("Aggressive")(state)
            update["risk_debate_state"]["neutral_history"] = "Invented response"
            return update
        self.assert_code("RISK_HISTORY_UPDATE_INVALID", self.guard.wrap_risk(bad, "Aggressive"), enter(self.guard))

    def test_combined_history_must_preserve_the_argument(self):
        def bad(state):
            update = risk_node("Aggressive")(state)
            update["risk_debate_state"]["history"] = "Missing the argument"
            return update
        self.assert_code("RISK_HISTORY_UPDATE_INVALID", self.guard.wrap_risk(bad, "Aggressive"), enter(self.guard))

    def test_risk_node_cannot_write_the_trader_plan(self):
        def bad(state):
            return {**risk_node("Aggressive")(state), "trader_investment_plan": "Changed"}
        self.assert_code("RISK_UPDATE_INVALID", self.guard.wrap_risk(bad, "Aggressive"), enter(self.guard))

    def test_changed_upstream_evidence_requires_review(self):
        state = enter(self.guard)
        state["news_report"] = "Changed evidence"
        self.assert_code("INPUT_CHANGED", self.guard.wrap_risk(risk_node("Aggressive"), "Aggressive"), state)

    def test_changed_portfolio_requires_review(self):
        state = enter(self.guard)
        state["portfolio_context"] = "A different supplied portfolio"
        self.assert_code("INPUT_CHANGED", self.guard.handoff, state)

    def test_changed_trader_plan_requires_review(self):
        state = enter(self.guard)
        state["trader_investment_plan"] += "\nChanged reasoning"
        self.assert_code("TRADER_PLAN_CHANGED", self.guard.handoff, state)

    def test_changed_risk_history_requires_review(self):
        state = enter(self.guard)
        state["risk_debate_state"]["history"] = "Changed history"
        self.assert_code("RISK_STATE_CHANGED", self.guard.handoff, state)

    def test_missing_control_prevents_unguarded_handoff(self):
        state = enter(self.guard)
        del state["stage3_control"]
        self.assert_code("CONTROL_STATE_INVALID", self.guard.handoff, state)

    def test_changed_round_budget_is_rejected(self):
        state = enter(self.guard)
        self.assert_code("CONTROL_ROUND_LIMIT_CHANGED", Stage3Guard(2).handoff, state)

    def test_complete_handoff_is_idempotent(self):
        state = finish(self.guard)
        apply_update(state, self.guard.handoff(state))
        self.assertEqual(self.guard.handoff(state)["stage3_control"]["status"], "READY")

    def test_risk_turns_stop_after_the_handoff(self):
        state = finish(self.guard)
        apply_update(state, self.guard.handoff(state))
        self.assert_code("HANDOFF_ALREADY_COMPLETE",
                         self.guard.wrap_risk(risk_node("Aggressive"), "Aggressive"), state)

    def test_no_extra_turn_is_allowed_before_the_gate(self):
        state = finish(self.guard)
        self.assert_code("TURN_LIMIT_REACHED",
                         self.guard.wrap_risk(risk_node("Aggressive"), "Aggressive"), state)

    def test_serialized_state_can_resume_at_the_next_role(self):
        state = enter(self.guard)
        apply_update(state, self.guard.wrap_risk(risk_node("Aggressive"), "Aggressive")(state))
        del state["messages"]
        state = json.loads(json.dumps(state))
        for role in ("Conservative", "Neutral"):
            apply_update(state, self.guard.wrap_risk(risk_node(role), role)(state))
        self.assertEqual(self.guard.handoff(state)["stage3_control"]["status"], "READY")

    def test_node_mutation_is_isolated_from_the_callers_state(self):
        def mutating(state):
            state["investment_plan"] = "Local mutation"
            return trader_node(state)
        state = initial_state()
        before = deepcopy(state)
        self.guard.wrap_trader(mutating)(state)
        self.assertEqual(state, before)


if __name__ == "__main__":
    unittest.main()
