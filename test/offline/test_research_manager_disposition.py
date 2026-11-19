"""Stage 2 Manager evidence-reference and disposition validation (Commit 3 fix).

Covers the five corrected behaviours:

1. The public ``ResearchPlan`` schema is unchanged; the enhanced path uses an
   internal ``EnhancedResearchPlan`` converted back to ``ResearchPlan`` for the
   public three-section ``investment_plan``.
2. Both the native structured route and the two text fallbacks
   (structured-unsupported and schema-parse-to-text) carry and validate evidence
   references and dispositions within the two-call budget.
3. Accepted claim ids are separate from disposition-eligible ids: unresolved
   high-priority claims require a disposition but cannot be cited as evidence.
4. The Manager may independently agree / oppose / leave unresolved regardless of
   the prior researcher response; duplicate or conflicting entries are rejected.
5. A directional recommendation must cite at least one eligible
   non-supporting-only source; a Hold may cite none.

Runtime failures propagate, fallback accounting and programmatic Hold are
preserved, and the disabled path is unchanged. Action-direction mapping is out of
scope.
"""

from __future__ import annotations

import copy
from unittest.mock import MagicMock

import pytest
from test_research_manager_evidence import (
    REPORTS,
    _partial_quality,
    _research_state,
)

from tradingagents.agents.managers.research_manager import create_research_manager
from tradingagents.agents.research_support.manager_plan import (
    EnhancedResearchPlan,
    ManagerDisposition,
    to_research_plan,
)
from tradingagents.agents.research_support.manager_validation import (
    manager_requirements,
    validate_manager_plan,
)
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan
from tradingagents.dataflows.config import run_config
from tradingagents.reliability import ErrorCategory

_DIRECTION_FOR = {
    PortfolioRating.BUY: "increase",
    PortfolioRating.OVERWEIGHT: "increase",
    PortfolioRating.HOLD: "maintain",
    PortfolioRating.UNDERWEIGHT: "reduce",
    PortfolioRating.SELL: "exit_or_avoid",
}


def _enhanced(recommendation=PortfolioRating.OVERWEIGHT, **kwargs):
    kwargs.setdefault("action_direction", _DIRECTION_FOR[recommendation])
    return EnhancedResearchPlan(
        recommendation=recommendation,
        rationale="Rationale text.",
        strategic_actions="Actions text.",
        **kwargs,
    )


def _disposition(claim_id, disposition, reason="because"):
    return ManagerDisposition(claim_id=claim_id, disposition=disposition, reason=reason)


def _requirements_state():
    """State with accepted high claims, an unresolved high claim, and a partial.

    bull-claim-00 accepted high (market, clean), bear-claim-00 accepted high
    (sentiment, supporting-only), bull-claim-01 unresolved high (sentiment). The
    unresolved claim requires a disposition but must not be citeable evidence.
    """
    state = _research_state()
    state["analyst_quality"] = _partial_quality()
    state.update(REPORTS)
    for ref in state["evidence_refs"]:
        if ref["report"] == "sentiment_report":
            ref["supporting"] = True
    return state


def _market_id(state):
    return next(r["id"] for r in state["evidence_refs"] if r["report"] == "market_report")


def _sentiment_id(state):
    return next(
        r["id"] for r in state["evidence_refs"] if r["report"] == "sentiment_report"
    )


def _good_dispositions():
    return [
        _disposition("bull-claim-00", "agree"),
        _disposition("bear-claim-00", "oppose"),
        _disposition("bull-claim-01", "unresolved"),
    ]


# --- 1. Public schema unchanged + conversion -------------------------------


@pytest.mark.unit
def test_public_research_plan_schema_is_three_fields_only():
    """The public ResearchPlan has exactly the original three fields."""
    assert set(ResearchPlan.model_fields) == {
        "recommendation", "rationale", "strategic_actions"
    }


@pytest.mark.unit
def test_enhanced_plan_converts_to_public_research_plan():
    enhanced = _enhanced(
        evidence_references=["x"], dispositions=[_disposition("bull-claim-00", "agree")]
    )
    public = to_research_plan(enhanced)
    assert isinstance(public, ResearchPlan)
    assert public.recommendation == enhanced.recommendation
    assert public.rationale == enhanced.rationale
    assert public.strategic_actions == enhanced.strategic_actions
    assert not hasattr(public, "dispositions")


# --- 3. Accepted vs disposition-eligible ids ------------------------------


@pytest.mark.unit
def test_unresolved_claim_requires_disposition_but_cannot_be_cited():
    state = _requirements_state()
    req = manager_requirements(state)
    # bull-claim-01 is unresolved (disposition-eligible, not accepted).
    assert "bull-claim-01" in req.disposition_claim_ids
    assert "bull-claim-01" not in req.accepted_claim_ids
    # Citing the unresolved claim as evidence is rejected even with full dispositions.
    plan = _enhanced(
        recommendation=PortfolioRating.HOLD,
        evidence_references=["bull-claim-01"],
        dispositions=_good_dispositions(),
    )
    problems = validate_manager_plan(plan, req)
    assert any("bull-claim-01" in p for p in problems)


@pytest.mark.unit
def test_missing_unresolved_disposition_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bull-claim-01" in p for p in problems)


# --- 4. Independent stance; duplicate/conflicting rejected ----------------


@pytest.mark.unit
def test_manager_may_disagree_with_recorded_response():
    state = _requirements_state()
    # Recorded: bull disagreed (oppose) with bear-claim-00.
    state["assignment_responses"] = [
        {
            "round": 1, "analyst": "bull", "assigned": ["bear-claim-00"],
            "responses": [{"target": "bear-claim-00", "stance": "oppose"}],
            "missing": [], "duplicate": [], "invalid": [], "unknown": [],
        }
    ]
    req = manager_requirements(state)
    # The Manager independently agrees with bear-claim-00; this must be allowed.
    plan = _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "agree"),
            _disposition("bull-claim-01", "unresolved"),
        ],
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_duplicate_or_conflicting_disposition_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bull-claim-00", "oppose"),  # conflicting repeat
            _disposition("bear-claim-00", "oppose"),
            _disposition("bull-claim-01", "unresolved"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bull-claim-00" in p for p in problems)


@pytest.mark.unit
def test_unknown_disposition_claim_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=_good_dispositions()
        + [_disposition("bear-claim-77", "unresolved")],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bear-claim-77" in p for p in problems)


@pytest.mark.unit
def test_blank_reason_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=[
            _disposition("bull-claim-00", "agree", reason="   "),
            _disposition("bear-claim-00", "oppose"),
            _disposition("bull-claim-01", "unresolved"),
        ],
    )
    assert validate_manager_plan(plan, req)


# --- 5. Directional source rule -------------------------------------------


@pytest.mark.unit
def test_directional_requires_a_non_supporting_source():
    state = _requirements_state()
    req = manager_requirements(state)
    # Sentiment is supporting-only; bear-claim-00 cites it; so citing only these
    # leaves no eligible non-supporting source.
    plan = _enhanced(
        recommendation=PortfolioRating.BUY,
        evidence_references=[_sentiment_id(state), "bear-claim-00"],
        dispositions=_good_dispositions(),
    )
    problems = validate_manager_plan(plan, req)
    assert any("non-supporting" in p.lower() for p in problems)


@pytest.mark.unit
def test_directional_with_clean_source_passes():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        recommendation=PortfolioRating.BUY,
        evidence_references=[_market_id(state)],
        dispositions=_good_dispositions(),
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_directional_with_no_references_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        recommendation=PortfolioRating.SELL,
        evidence_references=[],
        dispositions=_good_dispositions(),
    )
    assert validate_manager_plan(plan, req)


@pytest.mark.unit
def test_hold_may_have_no_directional_evidence():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _enhanced(
        recommendation=PortfolioRating.HOLD,
        evidence_references=[],
        dispositions=_good_dispositions(),
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_no_requirements_state_skips_validation():
    req = manager_requirements(None)
    plan = _enhanced(recommendation=PortfolioRating.BUY)
    assert validate_manager_plan(plan, req) == []


# --- Node integration: structured + both text fallbacks -------------------


def _manager_state():
    state = _requirements_state()
    state.update(
        {
            "company_of_interest": "NVDA",
            "asset_type": "stock",
            "instrument_context": "The instrument to analyze is `NVDA`.",
            "research_state": _requirements_state(),
            "investment_debate_state": {
                "history": "Bull Researcher: x\nBear Researcher: y",
                "bull_history": "Bull Researcher: x",
                "bear_history": "Bear Researcher: y",
                "current_response": "",
                "count": 2,
            },
        }
    )
    return state


def _valid_plan():
    state = _requirements_state()
    return _enhanced(
        evidence_references=[_market_id(state)],
        dispositions=_good_dispositions(),
    )


def _structured_llm(replies, side_effect=None):
    structured = MagicMock()
    if side_effect is not None:
        structured.invoke.side_effect = side_effect
    else:
        structured.invoke.side_effect = list(replies)
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = MagicMock(content="unused")
    return llm, structured


def _text_llm(texts):
    """A provider without structured output answering with ``texts`` in order."""
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.side_effect = [MagicMock(content=t) for t in texts]
    return llm


def _json_plan(recommendation="Overweight", refs=None, dispositions=None,
               action_direction="increase"):
    import json

    state = _requirements_state()
    refs = [_market_id(state)] if refs is None else refs
    dispositions = _good_dispositions() if dispositions is None else dispositions
    return json.dumps(
        {
            "recommendation": recommendation,
            "rationale": "Rationale text.",
            "strategic_actions": "Actions text.",
            "action_direction": action_direction,
            "evidence_references": refs,
            "dispositions": [
                {"claim_id": d.claim_id, "disposition": d.disposition, "reason": d.reason}
                for d in dispositions
            ],
        }
    )


@pytest.mark.unit
def test_valid_enhanced_structured_plan_passes_in_one_call():
    llm, structured = _structured_llm([_valid_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 1
    plan_text = result["investment_plan"]
    assert plan_text.startswith("**Recommendation**: Overweight")
    # Public three-section format only; no dispositions leak into the plan text.
    assert "disposition" not in plan_text.lower()
    assert "evidence_references" not in plan_text


@pytest.mark.unit
def test_invalid_structured_then_repair_accepted():
    bad = _enhanced(dispositions=[_disposition("bull-claim-00", "agree")])
    llm, structured = _structured_llm([bad, _valid_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_two_invalid_structured_replies_yield_hold():
    bad = _enhanced(dispositions=[_disposition("bull-claim-00", "agree")])
    llm, structured = _structured_llm([bad, bad])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2
    assert "**Recommendation**: Hold" in result["investment_plan"]


@pytest.mark.unit
def test_structured_unsupported_text_fallback_carries_dispositions():
    """Provider without structured output: a JSON text reply is parsed/validated."""
    llm = _text_llm([_json_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")
    # The JSON instructions were appended to the text prompt.
    first_prompt = llm.invoke.call_args_list[0].args[0]
    assert "dispositions" in first_prompt and "evidence_references" in first_prompt


@pytest.mark.unit
def test_structured_unsupported_text_fallback_repair_then_hold():
    """Both text replies fail disposition validation -> programmatic Hold."""
    missing = _json_plan(dispositions=[_disposition("bull-claim-00", "agree")])
    llm = _text_llm([missing, missing])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert llm.invoke.call_count == 2
    assert "**Recommendation**: Hold" in result["investment_plan"]


@pytest.mark.unit
def test_schema_parse_to_text_fallback_carries_dispositions():
    """A schema-parse miss on the structured call switches once to JSON text."""
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = None  # invoke_structured: schema-parse miss
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = MagicMock(content=_json_plan())
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 1
    assert llm.invoke.call_count == 1
    # The switched text prompt carries the enhanced JSON contract.
    text_prompt = llm.invoke.call_args_list[0].args[0]
    assert "dispositions" in text_prompt and "evidence_references" in text_prompt
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_schema_parse_to_text_fallback_invalid_then_hold():
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = None
    llm.with_structured_output.return_value = structured
    missing = _json_plan(dispositions=[_disposition("bull-claim-00", "agree")])
    llm.invoke.return_value = MagicMock(content=missing)
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert "**Recommendation**: Hold" in result["investment_plan"]


@pytest.mark.unit
def test_text_fallback_repair_uses_two_call_budget():
    """A failed JSON disposition earns exactly one text repair, then succeeds."""
    bad = _json_plan(dispositions=[_disposition("bull-claim-00", "agree")])
    llm = _text_llm([bad, _json_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    # First call records the structured-unsupported switch; repair is the 2nd call.
    assert llm.invoke.call_count == 2
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_schema_parse_fallback_records_once():
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = None
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = MagicMock(content=_json_plan())
    events = []
    import tradingagents.agents.managers.research_manager as rm

    original = rm.record_fallback

    def _spy(**kwargs):
        events.append(kwargs.get("reason_category"))
        return original(**kwargs)

    rm.record_fallback = _spy
    try:
        with run_config({"research_enabled": True}):
            create_research_manager(llm)(_manager_state())
    finally:
        rm.record_fallback = original
    assert ErrorCategory.SCHEMA_PARSE in events


# --- Runtime propagation, Hold, disabled path, no mutation ----------------


@pytest.mark.unit
def test_runtime_failure_propagates_and_is_not_hold():
    boom = TimeoutError("provider timed out")
    llm, structured = _structured_llm(None, side_effect=boom)
    with run_config({"research_enabled": True}), pytest.raises(TimeoutError):
        create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 1


@pytest.mark.unit
def test_runtime_failure_on_repair_propagates():
    bad = _enhanced(dispositions=[_disposition("bull-claim-00", "agree")])
    boom = TimeoutError("provider timed out")
    llm, structured = _structured_llm([bad, boom])
    with run_config({"research_enabled": True}), pytest.raises(TimeoutError):
        create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2


@pytest.mark.unit
def test_disabled_path_returns_public_plan_unchanged():
    """research_enabled=False keeps the original structured/template behaviour."""
    plan = ResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="r",
        strategic_actions="a",
    )
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = plan
    llm.with_structured_output.return_value = structured
    with run_config({"research_enabled": False}):
        result = create_research_manager(llm)(_manager_state())
    assert result["investment_plan"] == (
        "**Recommendation**: Overweight\n\n**Rationale**: r\n\n**Strategic Actions**: a"
    )


@pytest.mark.unit
def test_research_state_not_mutated_by_validation():
    state = _manager_state()
    before = copy.deepcopy(state["research_state"])
    llm, _structured = _structured_llm([_valid_plan()])
    with run_config({"research_enabled": True}):
        create_research_manager(llm)(state)
    assert state["research_state"] == before
