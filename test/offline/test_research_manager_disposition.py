"""Stage 2 Manager evidence-reference and disposition validation.

The enhanced Research Manager result must:

- reference only known accepted claim ids and valid evidence ids;
- give exactly one disposition with a nonblank reason for every eligible
  high-priority claim;
- reject missing, duplicate, unknown or contradictory dispositions;
- refuse a directional recommendation whose cited evidence is supporting-only
  partial data.

Validation failures use the existing single content-repair attempt and the
programmatic Hold after the second content failure. Runtime failures propagate
unchanged and never become Hold or free text. Action-direction mapping,
persistence, convergence and audit events are out of scope.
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

from tradingagents.agents.managers.research_manager import (
    ResearchPlanValidationError,
    create_research_manager,
)
from tradingagents.agents.research_support.manager_validation import (
    ManagerDisposition,
    manager_requirements,
    validate_manager_plan,
)
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan
from tradingagents.dataflows.config import run_config


def _plan(recommendation=PortfolioRating.OVERWEIGHT, **kwargs):
    return ResearchPlan(
        recommendation=recommendation,
        rationale="Rationale text.",
        strategic_actions="Actions text.",
        **kwargs,
    )


def _disposition(claim_id, disposition, reason="because"):
    return ManagerDisposition(claim_id=claim_id, disposition=disposition, reason=reason)


def _requirements_state():
    """A research_state with two eligible high-priority claims and one low.

    bull-claim-00 accepted high (market), bear-claim-00 accepted high (sentiment),
    bull-claim-01 unresolved medium (excluded from eligible high), and a
    supporting-only evidence id from the sentiment (partial) report.
    """
    state = _research_state()
    state["analyst_quality"] = _partial_quality()
    state.update(REPORTS)
    # Make the unresolved bull claim medium so it is not an eligible high claim.
    for record in state["claim_records"]:
        for claim in record.get("unresolved", []):
            claim["priority"] = "medium"
    # Mark the sentiment ref supporting-only (partial report) and keep market clean.
    for ref in state["evidence_refs"]:
        if ref["report"] == "sentiment_report":
            ref["supporting"] = True
    return state


# --- Reference validation --------------------------------------------------


@pytest.mark.unit
def test_references_to_known_claims_and_evidence_pass():
    state = _requirements_state()
    req = manager_requirements(state)
    evidence_id = state["evidence_refs"][0]["id"]
    plan = _plan(
        evidence_references=[evidence_id, "bull-claim-00"],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_unknown_reference_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(
        evidence_references=["ghost_claim_zzz"],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert problems


# --- Disposition completeness and uniqueness ------------------------------


@pytest.mark.unit
def test_missing_disposition_for_eligible_high_claim_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(
        dispositions=[_disposition("bull-claim-00", "agree")],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bear-claim-00" in p for p in problems)


@pytest.mark.unit
def test_duplicate_disposition_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert problems


@pytest.mark.unit
def test_unknown_disposition_claim_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
            _disposition("bear-claim-77", "unresolved"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bear-claim-77" in p for p in problems)


@pytest.mark.unit
def test_blank_reason_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    plan = _plan(
        dispositions=[
            _disposition("bull-claim-00", "agree", reason="   "),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert problems


@pytest.mark.unit
def test_contradictory_disposition_against_recorded_response_is_rejected():
    state = _requirements_state()
    # A recorded oppose for bear-claim-00; agreeing now contradicts it.
    state["assignment_responses"] = [
        {
            "round": 1, "analyst": "bull", "assigned": ["bear-claim-00"],
            "responses": [{"target": "bear-claim-00", "stance": "oppose"}],
            "missing": [], "duplicate": [], "invalid": [], "unknown": [],
        }
    ]
    req = manager_requirements(state)
    plan = _plan(
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "agree"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert any("bear-claim-00" in p for p in problems)


# --- Supporting-only partial directional rule -----------------------------


@pytest.mark.unit
def test_directional_plan_on_supporting_only_evidence_is_rejected():
    state = _requirements_state()
    req = manager_requirements(state)
    sentiment_id = next(
        r["id"] for r in state["evidence_refs"] if r["report"] == "sentiment_report"
    )
    plan = _plan(
        recommendation=PortfolioRating.BUY,
        evidence_references=[sentiment_id],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    problems = validate_manager_plan(plan, req)
    assert any("supporting" in p.lower() for p in problems)


@pytest.mark.unit
def test_directional_plan_with_clean_evidence_passes_supporting_rule():
    state = _requirements_state()
    req = manager_requirements(state)
    market_id = next(
        r["id"] for r in state["evidence_refs"] if r["report"] == "market_report"
    )
    plan = _plan(
        recommendation=PortfolioRating.BUY,
        evidence_references=[market_id],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_hold_is_allowed_on_supporting_only_evidence():
    state = _requirements_state()
    req = manager_requirements(state)
    sentiment_id = next(
        r["id"] for r in state["evidence_refs"] if r["report"] == "sentiment_report"
    )
    plan = _plan(
        recommendation=PortfolioRating.HOLD,
        evidence_references=[sentiment_id],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )
    assert validate_manager_plan(plan, req) == []


@pytest.mark.unit
def test_no_requirements_state_skips_validation():
    """With no research_state, a legacy plan is not forced to carry dispositions."""
    req = manager_requirements(None)
    plan = _plan()
    assert validate_manager_plan(plan, req) == []


# --- Node integration: repair budget, Hold, runtime propagation -----------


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
    market_id = next(
        r["id"] for r in state["evidence_refs"] if r["report"] == "market_report"
    )
    return _plan(
        evidence_references=[market_id],
        dispositions=[
            _disposition("bull-claim-00", "agree"),
            _disposition("bear-claim-00", "oppose"),
        ],
    )


def _structured_llm(replies, side_effect=None):
    structured = MagicMock()
    if side_effect is not None:
        structured.invoke.side_effect = side_effect
    else:
        structured.invoke.side_effect = list(replies)
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    return llm, structured


@pytest.mark.unit
def test_valid_dispositioned_plan_passes_in_one_call():
    llm, structured = _structured_llm([_valid_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 1
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_invalid_dispositions_are_repaired_then_accepted():
    bad = _plan(dispositions=[_disposition("bull-claim-00", "agree")])  # missing bear
    llm, structured = _structured_llm([bad, _valid_plan()])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2
    assert result["investment_plan"].startswith("**Recommendation**: Overweight")


@pytest.mark.unit
def test_two_invalid_dispositions_yield_programmatic_hold():
    bad = _plan(dispositions=[_disposition("bull-claim-00", "agree")])
    llm, structured = _structured_llm([bad, bad])
    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2
    assert "**Recommendation**: Hold" in result["investment_plan"]


@pytest.mark.unit
def test_runtime_failure_propagates_and_is_not_hold():
    boom = TimeoutError("provider timed out")
    llm, structured = _structured_llm(None, side_effect=boom)
    with run_config({"research_enabled": True}), pytest.raises(TimeoutError):
        create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 1


@pytest.mark.unit
def test_runtime_failure_on_repair_propagates():
    bad = _plan(dispositions=[_disposition("bull-claim-00", "agree")])
    boom = TimeoutError("provider timed out")
    structured = MagicMock()
    structured.invoke.side_effect = [bad, boom]
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    with run_config({"research_enabled": True}), pytest.raises(TimeoutError):
        create_research_manager(llm)(_manager_state())
    assert structured.invoke.call_count == 2


@pytest.mark.unit
def test_validation_error_is_the_existing_type():
    req = manager_requirements(_requirements_state())
    plan = _plan(dispositions=[])
    assert validate_manager_plan(plan, req)
    # The node surfaces failures as ResearchPlanValidationError (a ValueError).
    assert issubclass(ResearchPlanValidationError, ValueError)


@pytest.mark.unit
def test_research_state_not_mutated_by_validation():
    state = _manager_state()
    before = copy.deepcopy(state["research_state"])
    llm, _structured = _structured_llm([_valid_plan()])
    with run_config({"research_enabled": True}):
        create_research_manager(llm)(state)
    assert state["research_state"] == before
