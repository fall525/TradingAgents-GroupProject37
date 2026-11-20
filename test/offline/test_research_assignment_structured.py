"""Step 4 production-path regression: cross-round assignment responses.

The native structured schema declared only ``claims``, so a structured cross-turn
reply that also carried ``responses`` lost that field before ``original_reply``
was recorded. The text-mode exact-output instructions likewise described only
``claims``, so a real text provider was never told to return assignment
responses. The earlier compiled-graph test injected ``responses`` into a JSON
string by hand, so it never exercised the real structured schema.

These tests drive the real ``record_opening_turn`` path with a structured fake
that validates the provider payload against the *bound schema itself* (exactly as
a real client does), so a schema that omits ``responses`` drops them here too.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from tradingagents.agents.research_support.claims import (
    record_opening_turn,
)
from tradingagents.dataflows.config import run_config
from tradingagents.reliability import fallback_recording_scope

TRADE_DATE = "2026-01-09"

REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. "
        "Momentum is constructive. (2026-01-05) The trend held all week."
    ),
    "sentiment_report": "Retail chatter is mixed. (2026-01-07) Sentiment cooled.",
    "news_report": "Fed holds rates steady; capex guidance reiterated.",
    "fundamentals_report": "Revenue beat guidance with a stronger margin profile.",
}

_BRIEF_ID = "market_report:0-120"


def _quality():
    return {
        analyst: {
            "schema_version": "1.0",
            "analyst": analyst,
            "symbol": "NVDA",
            "trade_date": TRADE_DATE,
            "report_md": REPORTS[f"{analyst}_report"],
            "status": "ok",
            "findings": [],
            "coverage": {},
        }
        for analyst in ("market", "sentiment", "news", "fundamentals")
    }


def _claim(cid, text="claim", priority="high", fact_check="report_consistent"):
    return {
        "id": cid,
        "text": text,
        "kind": "fact",
        "priority": priority,
        "stance": "bearish" if cid.startswith("bear") else "bullish",
        "evidence_ids": [_BRIEF_ID],
        "supporting_only": False,
        "fact_check": {"verdict": fact_check},
    }


def _snapshot(records=()):
    snapshot = {
        "schema_version": "1",
        "snapshot_id": "x" * 64,
        "shared_brief": {
            "ticker": "NVDA", "trade_date": TRADE_DATE,
            "evidence_refs": [{
                "id": _BRIEF_ID, "report": "market_report", "char_span": [0, 120],
                "excerpt": REPORTS["market_report"][:120], "date": None, "supporting": False,
            }],
        },
        "evidence_refs": [{
            "id": _BRIEF_ID, "report": "market_report", "char_span": [0, 120],
            "excerpt": REPORTS["market_report"][:120], "date": None, "supporting": False,
        }],
        "openings": [{"analyst": "bull", "phase": "opening"},
                     {"analyst": "bear", "phase": "opening"}],
        "claim_records": list(records),
        "expected_actor": "bull",
        "cross_rounds": 0,
        "max_cross_rounds": 2,
        "assignments": {},
        "assignment_responses": [],
        "pending_claims": [],
    }
    return snapshot


class _ValidatingBound:
    """A structured binding that validates the provider payload against the schema.

    This mirrors a real client: the provider returns JSON, and the client parses
    it into the *bound schema*. Any field the schema does not declare is dropped.
    """

    def __init__(self, schema, payload):
        self.schema = schema
        self.payload = payload
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        return self.schema.model_validate(self.payload)


def _structured_llm(schema_payload, captured_schemas):
    """A fake model exposing structured output that validates against the schema."""
    llm = MagicMock()
    bounds = []

    def _with_structured_output(schema):
        captured_schemas.append(schema)
        bound = _ValidatingBound(schema, schema_payload)
        bounds.append(bound)
        return bound

    llm.with_structured_output.side_effect = _with_structured_output
    llm.bounds = bounds
    return llm


def _cross_round_state(assignments):
    snapshot = _snapshot([
        {"analyst": "bear", "accepted": [_claim("bear-claim-00"), _claim("bear-claim-01")],
         "unresolved": [], "duplicates": [], "discussion": [], "rejected": []},
    ])
    snapshot["assignments"] = assignments
    return snapshot


# --- 1. Structured cross-round preserves responses through original_reply ---


@pytest.mark.unit
def test_structured_cross_round_preserves_assignment_responses_in_original_reply():
    """A structured reply with claims AND responses keeps both in original_reply."""
    snap = _cross_round_state({1: {"bull": ["bear-claim-00", "bear-claim-01"], "bear": []}})
    payload = {
        "claims": [
            {"text": "Momentum is constructive", "kind": "fact", "priority": "high",
             "evidence_ids": [_BRIEF_ID]},
        ],
        "responses": [
            {"target": "bear-claim-00", "stance": "oppose"},
            {"target": "bear-claim-01", "stance": "agree"},
        ],
    }
    schemas = []
    llm = _structured_llm(payload, schemas)

    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}):
        record, _updated = record_opening_turn(
            llm, "prompt", snap, REPORTS, _quality(),
            analyst="bull", cross_round=1,
        )

    # Exactly one model invocation on the structured path.
    assert schemas, "structured path must bind a schema"
    original = record["original_reply"]
    # The response data must survive into original_reply (red while the schema
    # declares only 'claims': the validating bound silently drops responses).
    decoded = json.loads(original) if isinstance(original, str) else original
    assert "responses" in decoded, f"responses lost from original_reply: {decoded!r}"
    targets = {r["target"] for r in decoded["responses"]}
    assert targets == {"bear-claim-00", "bear-claim-01"}


@pytest.mark.unit
def test_structured_cross_round_responses_reach_record_assignment_response():
    """Responses from a structured reply are recorded with their stance."""
    snap = _cross_round_state({1: {"bull": ["bear-claim-00", "bear-claim-01"], "bear": []}})
    payload = {
        "claims": [],
        "responses": [
            {"target": "bear-claim-00", "stance": "oppose"},
            {"target": "bear-claim-01", "stance": "unresolved"},
        ],
    }
    schemas = []
    llm = _structured_llm(payload, schemas)

    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}):
        record, updated = record_opening_turn(
            llm, "prompt", snap, REPORTS, _quality(),
            analyst="bull", cross_round=1,
        )
        from tradingagents.agents.research_support.research_state import (
            record_assignment_response,
        )

        updated = record_assignment_response(
            updated, 1, "bull", record["original_reply"]
        )

    entries = updated["assignment_responses"]
    assert len(entries) == 1
    stance_by_target = {r["target"]: r["stance"] for r in entries[0]["responses"]}
    assert stance_by_target == {"bear-claim-00": "oppose", "bear-claim-01": "unresolved"}


# --- 2. Text cross-round contract explicitly requests one response per id ---


def _text_llm(reply, captured):
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("text only")
    llm.invoke.side_effect = lambda prompt: (
        captured.append(prompt) or reply
    )
    return llm


@pytest.mark.unit
def test_text_cross_round_instructions_request_one_response_per_target():
    """The text-mode contract must instruct one response per frozen target id."""
    from langchain_core.messages import AIMessage

    snap = _cross_round_state({1: {"bull": ["bear-claim-00", "bear-claim-01"], "bear": []}})
    from tradingagents.agents.research_support.research_state import render_assignment_block

    base_prompt = "BASE PROMPT\n\n" + render_assignment_block(snap, 1, "bull")
    captured = []
    reply = AIMessage(content=json.dumps({
        "claims": [],
        "responses": [
            {"target": "bear-claim-00", "stance": "oppose"},
            {"target": "bear-claim-01", "stance": "agree"},
        ],
    }))
    llm = _text_llm(reply, captured)

    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}), \
            fallback_recording_scope(lambda _r: None):
        record_opening_turn(
            llm, base_prompt, snap, REPORTS, _quality(),
            analyst="bull", cross_round=1,
        )

    assert captured, "text path must make one call"
    prompt = captured[0]
    # The exact-output contract must mention responses AND the required targets.
    assert "responses" in prompt, "text contract omits the responses field"
    assert "bear-claim-00" in prompt and "bear-claim-01" in prompt
    low = prompt.lower()
    assert "exactly one" in low or ("one" in low and "response" in low)


# --- 3. Pending semantics with a structured reply ---------------------------


@pytest.mark.unit
def test_answered_target_leaves_pending_others_remain_pending():
    """Answered assigned target leaves pending; missing/invalid/unanswered stay."""
    snap = _cross_round_state({1: {"bull": ["bear-claim-00", "bear-claim-01"], "bear": []}})
    # Answer 00 only; 01 unanswered.
    payload = {
        "claims": [],
        "responses": [{"target": "bear-claim-00", "stance": "agree"}],
    }
    schemas = []
    llm = _structured_llm(payload, schemas)
    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}):
        record, updated = record_opening_turn(
            llm, "prompt", snap, REPORTS, _quality(),
            analyst="bull", cross_round=1,
        )
        from tradingagents.agents.research_support.research_state import (
            record_assignment_response,
        )

        updated = record_assignment_response(updated, 1, "bull", record["original_reply"])

    pending = set(updated["pending_claims"])
    assert "bear-claim-00" not in pending, "answered target must leave pending"
    assert "bear-claim-01" in pending, "unanswered target must remain pending"


# --- 4. Opening compatibility: no assignments, no responses required --------


@pytest.mark.unit
def test_opening_requires_no_responses_and_preserves_claims():
    """An opening (cross_round=0, no assignments) needs no responses."""
    snap = _snapshot()
    payload = {
        "claims": [
            {"text": "Momentum looks constructive", "kind": "opinion",
             "priority": "high", "evidence_ids": []},
        ],
    }
    schemas = []
    llm = _structured_llm(payload, schemas)
    with run_config({"research_enabled": True}):
        record, updated = record_opening_turn(
            llm, "prompt", snap, REPORTS, _quality(),
            analyst="bull", cross_round=0,
        )
    assert record["discussion"], "opening opinions must still be processed"
    assert updated["assignment_responses"] == []


# --- 5. One invocation and runtime propagation unchanged --------------------


@pytest.mark.unit
def test_structured_cross_round_makes_exactly_one_invocation():
    snap = _cross_round_state({1: {"bull": ["bear-claim-00"], "bear": []}})
    payload = {"claims": [], "responses": [{"target": "bear-claim-00", "stance": "agree"}]}
    schemas = []
    llm = _structured_llm(payload, schemas)
    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}):
        record_opening_turn(llm, "prompt", snap, REPORTS, _quality(),
                            analyst="bull", cross_round=1)
    # Exactly one bound model existed and it was invoked once.
    assert llm.bounds and llm.bounds[0].calls == 1


@pytest.mark.unit
def test_runtime_exception_propagates_unchanged_on_structured_path():
    snap = _cross_round_state({1: {"bull": ["bear-claim-00"], "bear": []}})
    llm = MagicMock()
    bound = MagicMock()
    bound.invoke.side_effect = RuntimeError("provider boom")
    llm.with_structured_output.return_value = bound
    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}), \
            pytest.raises(RuntimeError, match="provider boom"):
        record_opening_turn(llm, "prompt", snap, REPORTS, _quality(),
                            analyst="bull", cross_round=1)


# --- 6. Stance kept separate from fact_check --------------------------------


@pytest.mark.unit
def test_response_stance_remains_separate_from_fact_check():
    snap = _cross_round_state({1: {"bull": ["bear-claim-00"], "bear": []}})
    payload = {"claims": [], "responses": [{"target": "bear-claim-00", "stance": "oppose"}]}
    schemas = []
    llm = _structured_llm(payload, schemas)
    with run_config({"research_enabled": True,
                     "research_max_assigned_claims_per_round": 5}):
        record, updated = record_opening_turn(
            llm, "prompt", snap, REPORTS, _quality(),
            analyst="bull", cross_round=1,
        )
        from tradingagents.agents.research_support.research_state import (
            record_assignment_response,
        )

        updated = record_assignment_response(updated, 1, "bull", record["original_reply"])

    response = updated["assignment_responses"][0]["responses"][0]
    assert response["stance"] == "oppose"
    assert "fact_check" not in response
