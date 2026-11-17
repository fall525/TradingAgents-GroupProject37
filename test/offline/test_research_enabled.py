"""Opt-in Research Manager path (``research_enabled``).

The flag defaults to false, so a run that never sets it keeps the existing
structured-or-free-text behavior. When enabled, the node requires the model's
native structured reply, validates it against ``ResearchPlan`` (one of the five
ratings, non-blank rationale and strategic actions) and renders it with
``render_research_plan``; a content failure raises instead of issuing another
request, switching to free text, or substituting a rating. Runtime errors such
as timeouts propagate unchanged.

The node is exercised directly with a fake model and a fixed offline fixture of
four analyst reports plus debate history.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from langchain_core.exceptions import OutputParserException

from cli.audit import AuditSession, render_markdown
from cli.stats_handler import StatsCallbackHandler
from tradingagents.agents.managers.research_manager import (
    ResearchPlanValidationError,
    _parse_research_text,
    create_research_manager,
)
from tradingagents.agents.schemas import PortfolioRating, ResearchPlan
from tradingagents.dataflows.config import run_config
from tradingagents.reliability import fallback_recording_scope

ANALYST_REPORTS = {
    "market_report": (
        "NVDA closed at 100.5, above its 50-day SMA, with RSI at 58. Momentum is "
        "constructive but not overbought."
    ),
    "sentiment_report": (
        "**Overall Sentiment:** **Mildly Bullish** (Score: 6.2/10). Reporting is "
        "positive on data-center demand; retail chatter is mixed."
    ),
    "news_report": (
        "Headlines focus on a new accelerator launch and steady cloud capex; one "
        "analyst flags valuation risk."
    ),
    "fundamentals_report": (
        "Revenue grew 32% year over year with a 74% gross margin; forward P/E is "
        "elevated relative to peers."
    ),
}

DEBATE_HISTORY = (
    "Bull Researcher: Accelerator demand and margin expansion support a premium "
    "multiple.\n"
    "Bear Researcher: The valuation already prices in years of growth; a capex "
    "pause would pressure estimates."
)


def _state() -> dict:
    return {
        "company_of_interest": "NVDA",
        **ANALYST_REPORTS,
        "investment_debate_state": {
            "history": DEBATE_HISTORY,
            "bull_history": "Bull Researcher: Accelerator demand.",
            "bear_history": "Bear Researcher: Valuation risk.",
            "current_response": "",
            "count": 1,
        },
    }


def _cacheable_plan() -> ResearchPlan:
    return ResearchPlan(
        recommendation=PortfolioRating.OVERWEIGHT,
        rationale="Bull case is stronger: demand and margin expansion dominate.",
        strategic_actions="Scale in over two weeks to a standard allocation; reassess on capex news.",
    )


def _fake_model(reply=None, side_effect=None) -> MagicMock:
    """A model whose native structured call returns ``reply`` or raises ``side_effect``."""
    structured = MagicMock()
    if side_effect is not None:
        structured.invoke.side_effect = side_effect
    else:
        structured.invoke.return_value = reply
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    return llm


@pytest.mark.unit
def test_flag_off_keeps_the_existing_behavior():
    """With no research_enabled in the run config, the node falls back as before."""
    plain = "**Recommendation**: Hold\n\n**Rationale**: x\n\n**Strategic Actions**: y"
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = MagicMock(content=plain)

    result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == plain


@pytest.mark.unit
def test_valid_plan_renders_in_one_call():
    """A valid native structured reply is rendered and returned in a single call."""
    llm = _fake_model(reply=_cacheable_plan())

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == (
        "**Recommendation**: Overweight\n"
        "\n"
        "**Rationale**: Bull case is stronger: demand and margin expansion dominate.\n"
        "\n"
        "**Strategic Actions**: Scale in over two weeks to a standard allocation; "
        "reassess on capex news."
    )
    # Preserves the node's return keys and the debate round count.
    assert result["investment_debate_state"]["count"] == 1
    assert result["investment_debate_state"]["current_response"] == result["investment_plan"]
    llm.with_structured_output.return_value.invoke.assert_called_once()
    llm.invoke.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize("field", ["rationale", "strategic_actions"])
def test_blank_structured_reply_twice_returns_programmatic_hold(field):
    """A blank field twice (first reply and its repair) yields a programmatic Hold."""
    plan = _cacheable_plan().model_copy(update={field: "   "})
    llm = _fake_model(reply=plan)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert "**Recommendation**: Hold" in ip
    assert field.replace("_", " ") in ip  # the failure is explained in Rationale
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_rating_outside_the_five_tiers_is_a_parse_miss_then_switches_to_text():
    """An invalid rating fails the schema (a known parse miss); the second call is text,
    and the text rating is what decides — never a substituted Hold."""
    unknown = MagicMock()

    def raise_validation_error(_prompt):
        ResearchPlan(recommendation="Strong Buy", rationale="r", strategic_actions="a")

    unknown.invoke.side_effect = raise_validation_error
    llm = MagicMock()
    llm.with_structured_output.return_value = unknown
    llm.invoke.return_value = MagicMock(content=VALID_TEXT)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    assert "**Recommendation**: Overweight" in result["investment_plan"]
    assert unknown.invoke.call_count == 1
    llm.invoke.assert_called_once()


@pytest.mark.unit
def test_timeout_propagates_unchanged():
    """A provider timeout on the enabled path surfaces unchanged; no fallback fires."""
    timeout = TimeoutError("request timed out")
    llm = _fake_model(side_effect=timeout)

    with run_config({"research_enabled": True}), pytest.raises(TimeoutError) as caught:
        create_research_manager(llm)(_state())

    assert caught.value is timeout
    llm.invoke.assert_not_called()


# ---------------------------------------------------------------------------
# Plain-text replies on the opt-in path (provider lacks structured support)
# ---------------------------------------------------------------------------

VALID_TEXT = (
    "**Recommendation**: Overweight\n"
    "\n"
    "**Rationale**: Demand and margin expansion dominate; the bear case does not\n"
    "offset the growth trajectory.\n"
    "\n"
    "**Strategic Actions**: Scale into a standard allocation over two weeks;\n"
    "reassess on capex news.\n"
)


def _text_only_model(text: str) -> MagicMock:
    """A provider that explicitly lacks structured output and answers in plain text."""
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.return_value = MagicMock(content=text)
    return llm


@pytest.mark.unit
def test_valid_text_renders_in_one_call_with_multiline_bodies():
    """Accepted text becomes a plan via the shared renderer in a single model call."""
    llm = _text_only_model(VALID_TEXT)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == (
        "**Recommendation**: Overweight\n"
        "\n"
        "**Rationale**: Demand and margin expansion dominate; the bear case does not\n"
        "offset the growth trajectory.\n"
        "\n"
        "**Strategic Actions**: Scale into a standard allocation over two weeks;\n"
        "reassess on capex news."
    )
    assert result["investment_debate_state"]["current_response"] == result["investment_plan"]
    llm.invoke.assert_called_once()


@pytest.mark.unit
@pytest.mark.parametrize("heading", ["Recommendation", "Rationale", "Strategic Actions"])
def test_missing_heading_is_rejected(heading):
    """Dropping any one section heading fails the section contract."""
    text = "\n".join(
        line for line in VALID_TEXT.splitlines()
        if not line.startswith(f"**{heading}**")
    )

    with pytest.raises(ResearchPlanValidationError, match="exactly one each"):
        _parse_research_text(text)


@pytest.mark.unit
@pytest.mark.parametrize("heading", ["Recommendation", "Rationale", "Strategic Actions"])
def test_duplicate_heading_is_rejected(heading):
    """Repeating a section heading fails the section contract."""
    text = VALID_TEXT + f"\n**{heading}**: again\n"

    with pytest.raises(ResearchPlanValidationError, match="exactly one each"):
        _parse_research_text(text)


@pytest.mark.unit
def test_out_of_order_headings_are_rejected():
    """All three headings present but not in the required order fails the contract."""
    text = (
        "**Rationale**: Demand dominates.\n"
        "\n"
        "**Recommendation**: Overweight\n"
        "\n"
        "**Strategic Actions**: Scale in.\n"
    )

    with pytest.raises(ResearchPlanValidationError, match="exactly one each"):
        _parse_research_text(text)


@pytest.mark.unit
def test_invalid_text_rating_is_rejected():
    """A rating outside the five tiers is rejected at the boundary, not substituted."""
    text = VALID_TEXT.replace("**Recommendation**: Overweight", "**Recommendation**: Strong Buy")

    with pytest.raises(ResearchPlanValidationError, match="invalid recommendation"):
        _parse_research_text(text)


@pytest.mark.unit
@pytest.mark.parametrize("field", ["rationale", "strategic_actions"])
def test_blank_text_body_is_rejected(field):
    """A heading with a blank body reuses the shared field validator and is rejected."""
    text = VALID_TEXT.replace(
        {
            "rationale": "Demand and margin expansion dominate; the bear case does not\n"
                         "offset the growth trajectory.",
            "strategic_actions": "Scale into a standard allocation over two weeks;\n"
                                 "reassess on capex news.",
        }[field],
        "   ",
    )

    with pytest.raises(ResearchPlanValidationError, match=field.replace("_", " ")):
        _parse_research_text(text)


# ---------------------------------------------------------------------------
# One repair request when a reply fails content validation
# ---------------------------------------------------------------------------


def _sequence_model(*replies) -> MagicMock:
    """A structured-capable model that answers with ``replies`` in order."""
    structured = MagicMock()
    structured.invoke.side_effect = list(replies)
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    return llm


@pytest.mark.unit
def test_a_missing_rationale_is_repaired_in_exactly_two_calls():
    """A blank Rationale earns one repair on the same route; the second reply is valid."""
    broken = _cacheable_plan().model_copy(update={"rationale": "   "})
    valid = _cacheable_plan()
    llm = _sequence_model(broken, valid)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    assert result["investment_plan"] == (
        "**Recommendation**: Overweight\n"
        "\n"
        "**Rationale**: Bull case is stronger: demand and margin expansion dominate.\n"
        "\n"
        "**Strategic Actions**: Scale in over two weeks to a standard allocation; "
        "reassess on capex news."
    )
    structured = llm.with_structured_output.return_value
    assert structured.invoke.call_count == 2
    # The repair keeps the original research input and names the specific problem.
    repair_prompt = structured.invoke.call_args_list[1].args[0]
    assert "Debate History" in repair_prompt
    assert "rationale is blank" in repair_prompt


@pytest.mark.unit
def test_timeout_on_the_first_call_propagates_without_a_repair():
    """A runtime error on the first call is not a content failure: it surfaces unchanged."""
    timeout = TimeoutError("request timed out")
    llm = _sequence_model(timeout)

    with run_config({"research_enabled": True}), pytest.raises(TimeoutError) as caught:
        create_research_manager(llm)(_state())

    assert caught.value is timeout
    assert llm.with_structured_output.return_value.invoke.call_count == 1


@pytest.mark.unit
def test_timeout_during_repair_propagates_unchanged():
    """A runtime error on the repair call also surfaces unchanged; no third call."""
    broken = _cacheable_plan().model_copy(update={"rationale": "   "})
    timeout = TimeoutError("repair timed out")
    llm = _sequence_model(broken, timeout)

    with run_config({"research_enabled": True}), pytest.raises(TimeoutError) as caught:
        create_research_manager(llm)(_state())

    assert caught.value is timeout
    assert llm.with_structured_output.return_value.invoke.call_count == 2


# ---------------------------------------------------------------------------
# Known structured parse miss: one switch to text within the two-call budget
# ---------------------------------------------------------------------------


def _parse_miss_model(*, text: str) -> MagicMock:
    """Structured call raises a known parse failure; the plain-text call answers."""
    structured = MagicMock()
    structured.invoke.side_effect = OutputParserException("could not parse structured output")
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    llm.invoke.return_value = MagicMock(content=text)
    return llm


@pytest.mark.unit
def test_structured_parse_failure_then_valid_text_switches_once():
    """A parse miss uses the second call on text, records one switch, and yields a plan."""
    llm = _parse_miss_model(text=VALID_TEXT)
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    assert "**Recommendation**: Overweight" in result["investment_plan"]
    assert llm.with_structured_output.return_value.invoke.call_count == 1
    assert llm.invoke.call_count == 1
    assert len(records) == 1
    assert records[0]["from_target"] == "structured"
    assert records[0]["to_target"] == "free_text"
    assert records[0]["reason_category"] == "schema_parse"


@pytest.mark.unit
def test_structured_parse_failure_then_invalid_text_returns_programmatic_hold():
    """Parse miss then bad text: both calls spent, a programmatic Hold, one switch record."""
    invalid = "**Recommendation**: Overweight\n\n**Strategic Actions**: go\n"  # no Rationale
    llm = _parse_miss_model(text=invalid)
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert ip.startswith("**Recommendation**: Hold\n")
    assert "**Rationale**:" in ip and "**Strategic Actions**:" in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 1
    assert llm.invoke.call_count == 1
    assert len(records) == 1
    assert records[0]["reason_category"] == "schema_parse"


@pytest.mark.integration
@pytest.mark.parametrize("switch_to_text", [True, False], ids=["parse_switch_then_hold", "repair_then_hold"])
def test_m4_b_research_hold_audits_only_actual_fallback(tmp_path, switch_to_text):
    """Run the real Research Manager and Audit recorder with offline model replies."""
    if switch_to_text:
        llm = _parse_miss_model(text="**Recommendation**: Overweight\n\n**Strategic Actions**: go\n")
    else:
        invalid = _cacheable_plan().model_copy(update={"rationale": "   "})
        llm = _sequence_model(invalid, invalid)

    run_dir = tmp_path / "run"
    session = AuditSession.begin(
        run_dir=run_dir,
        descriptor={"ticker": "NVDA", "trade_date": "2024-03-15"},
        config={"results_dir": str(tmp_path)},
        stats_handler=StatsCallbackHandler(),
    )
    final_state = None
    try:
        with run_config({"research_enabled": True}):
            result = create_research_manager(llm)(_state())
        # The fixture completes the downstream run after the real research node.
        final_state = {"final_trade_decision": "Rating: Hold", "final_rating": "Hold"}
    finally:
        facts = session.finish(status="success" if final_state else "failed", final_state=final_state)

    assert result["investment_plan"].startswith("**Recommendation**: Hold\n")
    assert "plan could not be validated" in result["investment_plan"]
    assert llm.with_structured_output.return_value.invoke.call_count == (1 if switch_to_text else 2)
    assert llm.invoke.call_count == int(switch_to_text)
    assert (facts["run"]["status"], facts["run"]["audit_status"]) == ("success", "complete")
    reliability = facts["reliability"]
    expected = [{"component": "Research Manager", "operation": "invoke_structured_or_freetext",
                 "from_target": "structured", "to_target": "free_text", "reason_category": "schema_parse",
                 "guarantee_degraded": True, "count": 1}] if switch_to_text else []
    assert reliability["technical_fallback_count"] == int(switch_to_text)
    assert reliability["fallbacks"] == expected
    audit_dir = run_dir / "audit"
    assert json.loads((audit_dir / "run_audit.json").read_text(encoding="utf-8")) == facts
    assert (audit_dir / "run_audit.md").read_text(encoding="utf-8") == render_markdown(facts)


@pytest.mark.unit
def test_structured_timeout_does_not_switch_to_text():
    """A timeout is a runtime failure, not a parse miss: it propagates, no text call."""
    timeout = TimeoutError("structured timed out")
    structured = MagicMock()
    structured.invoke.side_effect = timeout
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append), \
            pytest.raises(TimeoutError) as caught:
        create_research_manager(llm)(_state())

    assert caught.value is timeout
    assert structured.invoke.call_count == 1
    llm.invoke.assert_not_called()
    assert records == []


# ---------------------------------------------------------------------------
# Remaining two-call-budget edge cases
# ---------------------------------------------------------------------------


def _text_sequence_model(*texts: str) -> MagicMock:
    """A provider lacking structured output that answers in text from ``texts`` in order."""
    llm = MagicMock()
    llm.with_structured_output.side_effect = NotImplementedError("provider unsupported")
    llm.invoke.side_effect = [MagicMock(content=t) for t in texts]
    return llm


@pytest.mark.unit
def test_first_text_reply_invalid_then_valid_repair_records_switch_once():
    """Without structured support, bad first text gets one text repair; switch recorded once."""
    invalid = "**Recommendation**: Overweight\n\n**Strategic Actions**: go\n"  # no Rationale
    llm = _text_sequence_model(invalid, VALID_TEXT)
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    assert "**Recommendation**: Overweight" in result["investment_plan"]
    assert llm.invoke.call_count == 2
    assert len(records) == 1
    assert records[0]["reason_category"] == "structured_unsupported"
    assert records[0]["from_target"] == "structured"
    assert records[0]["to_target"] == "free_text"


@pytest.mark.unit
def test_blank_structured_reply_then_parse_failure_returns_programmatic_hold():
    """Content failure repaired into a parse miss: both calls spent, a Hold, no fallback."""
    broken = _cacheable_plan().model_copy(update={"rationale": "   "})
    structured = MagicMock()
    structured.invoke.side_effect = [
        broken,
        OutputParserException("could not parse structured output"),
    ]
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert ip.startswith("**Recommendation**: Hold\n")
    assert "**Rationale**:" in ip and "**Strategic Actions**:" in ip
    assert structured.invoke.call_count == 2
    llm.invoke.assert_not_called()
    assert records == []


# ---------------------------------------------------------------------------
# Programmatic Hold after two content-validation failures
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_two_structured_content_failures_return_programmatic_hold_without_fallback():
    """Both structured replies fail content validation: a Hold, two calls, no fallback."""
    blank = _cacheable_plan().model_copy(update={"rationale": "   "})
    llm = _sequence_model(blank, blank)
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert ip.startswith("**Recommendation**: Hold\n")
    assert "**Rationale**: The Research Manager's plan could not be validated" in ip
    assert "Validation failure: Research Manager rationale is blank." in ip
    assert "Reassess" in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()
    assert records == []


@pytest.mark.unit
def test_two_text_content_failures_return_programmatic_hold_with_one_unsupported_record():
    """Without structured support, two bad text replies yield a Hold; only the switch is recorded."""
    invalid = "**Recommendation**: Overweight\n\n**Strategic Actions**: go\n"  # no Rationale
    llm = _text_sequence_model(invalid, invalid)
    records = []

    with run_config({"research_enabled": True}), fallback_recording_scope(records.append):
        result = create_research_manager(llm)(_state())

    assert result["investment_plan"].startswith("**Recommendation**: Hold\n")
    assert llm.invoke.call_count == 2
    assert [r["reason_category"] for r in records] == ["structured_unsupported"]


@pytest.mark.unit
def test_a_valid_model_generated_hold_keeps_its_own_rationale():
    """A Hold the model produced and that validates is not replaced by the programmatic one."""
    model_hold = ResearchPlan(
        recommendation=PortfolioRating.HOLD,
        rationale="Evidence is genuinely balanced after weighing both sides.",
        strategic_actions="Maintain the position; reassess after the next earnings call.",
    )
    llm = _sequence_model(model_hold)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert "**Recommendation**: Hold" in ip
    assert "Evidence is genuinely balanced after weighing both sides." in ip
    assert "could not be validated" not in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 1


# --- Duplicate section headings (research_enabled=True) --------------------

_HEADINGS = ("Recommendation", "Rationale", "Strategic Actions")


def _heading_counts(plan_text: str) -> dict[str, int]:
    """Count exact section headings in a rendered plan (line-start, '**Heading**:')."""
    import re

    counts = {}
    for name in _HEADINGS:
        counts[name] = len(
            re.findall(rf"^\*\*{name}\*\*:", plan_text, re.MULTILINE)
        )
    return counts


@pytest.mark.unit
@pytest.mark.parametrize("field", ["rationale", "strategic_actions"])
@pytest.mark.parametrize("heading", _HEADINGS)
def test_embedded_heading_is_a_validation_error(field, heading):
    """An extra section heading inside rationale/strategic_actions fails validation.

    The structured reply embeds a heading on its own line in one body field; it
    must be treated as a ResearchPlanValidationError, so the reply is repaired
    rather than rendered with a duplicate section.
    """
    broken = _cacheable_plan().model_copy(
        update={field: f"Lead line.\n**{heading}**: extra text that duplicates a section."}
    )
    repaired = _cacheable_plan()
    llm = _sequence_model(broken, repaired)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert _heading_counts(ip) == {"Recommendation": 1, "Rationale": 1, "Strategic Actions": 1}
    # One repair: two structured calls, no free-text call.
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_embedded_heading_is_repaired_then_valid():
    """A single duplicate is repaired on the second call and the valid plan is used."""
    broken = _cacheable_plan().model_copy(
        update={"strategic_actions": "Do X.\n**Recommendation**: Buy everything."}
    )
    repaired = _cacheable_plan().model_copy(
        update={"strategic_actions": "Scale in over two weeks."}
    )
    llm = _sequence_model(broken, repaired)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert ip.count("**Recommendation**:") == 1
    assert ip.count("**Rationale**:") == 1
    assert ip.count("**Strategic Actions**:") == 1
    assert "Scale in over two weeks." in ip
    assert "Buy everything" not in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_embedded_heading_persisting_returns_formatted_hold():
    """A duplicate that recurs on the repair yields a correctly formatted Hold."""
    broken = _cacheable_plan().model_copy(
        update={"rationale": "Case.\n**Rationale**: again.\n**Rationale**: and again."}
    )
    llm = _sequence_model(broken, broken)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert _heading_counts(ip) == {"Recommendation": 1, "Rationale": 1, "Strategic Actions": 1}
    assert "**Recommendation**: Hold" in ip
    assert "could not be validated" in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_standalone_cr_before_embedded_heading_is_repaired_then_valid():
    """A standalone CR before an embedded heading is caught; a valid repair is accepted."""
    broken = _cacheable_plan().model_copy(
        update={"rationale": "Lead line.\r**Recommendation**: buy everything."}
    )
    repaired = _cacheable_plan()
    llm = _sequence_model(broken, repaired)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert _heading_counts(ip) == {"Recommendation": 1, "Rationale": 1, "Strategic Actions": 1}
    assert "**Recommendation**: Overweight" in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()


@pytest.mark.unit
def test_standalone_cr_embedded_heading_persisting_returns_hold():
    """A standalone CR duplicate that recurs yields a Hold with exactly three headings."""
    broken = _cacheable_plan().model_copy(
        update={"rationale": "Lead line.\r**Recommendation**: buy everything."}
    )
    llm = _sequence_model(broken, broken)

    with run_config({"research_enabled": True}):
        result = create_research_manager(llm)(_state())

    ip = result["investment_plan"]
    assert _heading_counts(ip) == {"Recommendation": 1, "Rationale": 1, "Strategic Actions": 1}
    assert "**Recommendation**: Hold" in ip
    assert "could not be validated" in ip
    assert llm.with_structured_output.return_value.invoke.call_count == 2
    llm.invoke.assert_not_called()
