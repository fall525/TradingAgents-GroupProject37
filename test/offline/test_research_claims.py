"""S2-S-1: enhanced opening claims for the Bull and Bear researchers.

Each enhanced opening records the claims made in the model's reply against the
same shared research brief that both opening prompts display. Claim IDs are
assigned in code (``{analyst}-claim-NN``), every supplied citation is validated
against the brief, and a fact with no eligible citation is rejected. Uncited
opinions survive only as discussion/audit material, never as accepted evidence.

The step covers recording only: exactly one model invocation per enhanced
opening, chosen *before* the call (structured when supported, validated text when
structured output is explicitly unsupported), a malformed structured reply is a
rejection after that single call, and runtime exceptions propagate unchanged.

The Manager's consumption of these claims is a separate step and is not tested
here. Requirement scope: S2-S-1 (no REQ id registered yet; the trace-matrix row
is a documentation gap reported to the supervisor).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.research_support.claims import (
    OpeningClaim,
    extract_opening_claims,
    parse_opening_claims,
)
from tradingagents.agents.researchers.bear_researcher import create_bear_researcher
from tradingagents.agents.researchers.bull_researcher import create_bull_researcher
from tradingagents.agents.state import AgentState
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

BRIEF_HEADING = "Shared research brief"


# --- Fixtures ---------------------------------------------------------------


def _quality():
    """All-ok Stage 1 envelopes read from the original analyst_quality channel."""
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


def _base_state():
    return {
        "messages": [HumanMessage(content="NVDA")],
        "company_of_interest": "NVDA",
        "asset_type": "stock",
        "trade_date": TRADE_DATE,
        "instrument_context": "The instrument to analyze is `NVDA`.",
        **REPORTS,
        "analyst_quality": _quality(),
        "investment_debate_state": {
            "history": "",
            "bull_history": "",
            "bear_history": "",
            "current_response": "",
            "count": 0,
        },
    }


def _draft(text, kind="fact", priority="high", evidence_ids=None):
    return OpeningClaim(
        text=text,
        kind=kind,
        priority=priority,
        evidence_ids=list(evidence_ids or []),
    )


def _brief_refs(brief):
    """The evidence refs of a rendered brief snapshot, keyed by their id."""
    return {ref["id"]: ref for ref in brief}


def _built_brief(state=None):
    """Build the shared brief the researchers render, via the public builder."""
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    snapshot = build_research_state(state or _base_state(), phase="opening")
    return snapshot["evidence_refs"]


# --- A. Evidence IDs visible in both opening prompts ------------------------


def _fake_structured_llm(draft, captured, text="raw reply"):
    """A fake model exposing structured output and a text route.

    ``with_structured_output`` returns a bound model whose ``invoke`` returns
    ``draft`` and records every prompt. The plain ``invoke`` records prompts and
    returns ``text``. ``captured`` keeps ``(route, prompt)`` tuples so tests can
    count invocations per route.
    """
    llm = MagicMock()
    structured = MagicMock()
    structured.invoke.side_effect = lambda prompt: (
        captured.append(("structured", prompt)) or draft
    )
    llm.with_structured_output.return_value = structured
    llm.invoke.side_effect = lambda prompt: (
        captured.append(("text", prompt)) or AIMessage(content=text)
    )
    return llm


def _compiled_debate(bull_llm, bear_llm):
    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(bull_llm))
    graph.add_node("Bear Researcher", create_bear_researcher(bear_llm))
    graph.add_edge(START, "Bull Researcher")
    graph.add_edge("Bull Researcher", "Bear Researcher")
    graph.add_edge("Bear Researcher", END)
    return graph.compile()


@pytest.mark.unit
def test_both_opening_prompts_show_exact_evidence_ids():
    """Each brief line in both opening prompts carries its exact evidence id."""
    captured = []
    refs = _built_brief()
    expected_ids = {ref["id"] for ref in refs}

    bull_llm = _fake_structured_llm(_draft("Bull fact", evidence_ids=["x"]), captured)
    bear_llm = _fake_structured_llm(_draft("Bear fact", evidence_ids=["y"]), captured)

    with run_config({"research_enabled": True}):
        result = _compiled_debate(bull_llm, bear_llm).invoke(_base_state())

    # The recorded refs and the rendered refs are the same set.
    assert {ref["id"] for ref in result["research_state"]["evidence_refs"]} == expected_ids
    assert expected_ids  # the fixture brief is non-empty

    prompts = [prompt for _route, prompt in captured]
    assert len(prompts) == 2
    for prompt in prompts:
        assert BRIEF_HEADING in prompt
        for ref_id in expected_ids:
            assert f"id={ref_id}" in prompt, f"evidence id not visible: {ref_id}"


# --- B. Shared-brief validation (pure parser) -------------------------------


def test_valid_fact_with_known_id_is_accepted():
    """A fact citing a real brief id is accepted and gets a code-assigned id."""
    refs = _built_brief()
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    result = parse_opening_claims(
        _draft("Momentum is constructive", evidence_ids=[market_id]),
        refs,
        analyst="bull",
    )

    assert result["rejected"] == []
    assert len(result["accepted"]) == 1
    accepted = result["accepted"][0]
    assert accepted["id"] == "bull-claim-00"
    assert accepted["text"] == "Momentum is constructive"
    assert accepted["supporting_only"] is False


def test_missing_citation_for_fact_is_rejected():
    """A fact with no citation is rejected (no_evidence), not accepted."""
    refs = _built_brief()
    result = parse_opening_claims(
        _draft("Revenue will double next year", evidence_ids=[]),
        refs,
        analyst="bull",
    )

    assert result["accepted"] == []
    assert [r["reason"] for r in result["rejected"]] == ["no_evidence"]
    assert "Revenue will double next year" not in [c["text"] for c in result["accepted"]]


def test_unknown_citation_is_rejected():
    """A fact citing an id absent from the brief is rejected (unknown_evidence_id)."""
    refs = _built_brief()
    result = parse_opening_claims(
        _draft("Unbacked price target", evidence_ids=["bogus_report:1-2"]),
        refs,
        analyst="bull",
    )

    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "unknown_evidence_id"
    assert "Unbacked price target" not in [c["text"] for c in result["accepted"]]


def test_ineligible_citation_is_rejected():
    """A citation to a source that was filtered out is ineligible, not accepted.

    Here the news report is entirely future-dated relative to the trade date, so
    it never appears in ``evidence_refs``. A fact citing a plausible news span is
    rejected as ``ineligible_evidence_id``; the same fact citing a valid market
    id is accepted.
    """
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    state = _base_state()
    state["news_report"] = "(2026-02-01) A future headline only."
    refs = build_research_state(state, phase="opening")["evidence_refs"]
    assert all(ref["report"] != "news_report" for ref in refs)
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    rejected = parse_opening_claims(
        _draft("A news underpinning", evidence_ids=["news_report:0-10"]),
        refs,
        analyst="bear",
    )
    assert rejected["accepted"] == []
    assert rejected["rejected"][0]["reason"] == "ineligible_evidence_id"

    accepted = parse_opening_claims(
        _draft("A market underpinning", evidence_ids=[market_id]),
        refs,
        analyst="bear",
    )
    assert accepted["rejected"] == []
    assert len(accepted["accepted"]) == 1


def test_uncited_opinion_goes_to_discussion_not_accepted():
    """An uncited opinion survives as discussion material, never as evidence."""
    refs = _built_brief()
    result = parse_opening_claims(
        _draft("I think the market is too pessimistic", kind="opinion", evidence_ids=[]),
        refs,
        analyst="bear",
    )

    assert result["accepted"] == []
    assert result["rejected"] == []
    assert [c["text"] for c in result["discussion"]] == [
        "I think the market is too pessimistic"
    ]


def test_partial_source_claim_is_supporting_only():
    """A claim citing a partial (supporting) source is accepted as supporting-only.

    The brief ref may come from a partial analyst, already rendered as supporting
    context by ``build_research_state``. The claim must carry
    ``supporting_only=True`` so a partial source never counts as standalone
    evidence.
    """
    from tradingagents.agents.research_support.research_state import (
        build_research_state,
    )

    state = _base_state()
    state["analyst_quality"] = {
        **_quality(),
            "sentiment": {
                **_quality()["sentiment"],
                "status": "partial",
                "findings": [],
                "coverage": {"sources": {"reddit": "unavailable_placeholder"}},
            },
    }
    refs = build_research_state(state, phase="opening")["evidence_refs"]
    sentiment_id = next(ref["id"] for ref in refs if ref["report"] == "sentiment_report")

    result = parse_opening_claims(
        _draft("Chatter is mixed", evidence_ids=[sentiment_id]), refs, analyst="bull"
    )
    assert result["rejected"] == []
    assert result["accepted"][0]["supporting_only"] is True


def test_invalid_kind_and_priority_rejected():
    """Out-of-vocabulary kind or priority is rejected with a machine reason."""
    refs = _built_brief()
    # Raw dicts bypass the pydantic enum so the parser must reject them.
    bad_kind = parse_opening_claims(
        {"text": "text", "kind": "rumor", "priority": "high",
         "evidence_ids": [refs[0]["id"]]},
        refs, analyst="bull",
    )
    assert bad_kind["accepted"] == []
    assert bad_kind["rejected"][0]["reason"] == "invalid_kind"

    bad_priority = parse_opening_claims(
        {"text": "text", "kind": "fact", "priority": "urgent",
         "evidence_ids": [refs[0]["id"]]},
        refs, analyst="bull",
    )
    assert bad_priority["accepted"] == []
    assert bad_priority["rejected"][0]["reason"] == "invalid_priority"


def test_empty_text_rejected():
    """A claim with blank text is rejected (missing_text)."""
    refs = _built_brief()
    result = parse_opening_claims(
        _draft("   ", evidence_ids=[refs[0]["id"]]), refs, analyst="bull"
    )
    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "missing_text"


# --- C. Exactly one invocation, chosen before the call ---------------------


def test_structured_supported_uses_one_structured_call():
    """When structured output binds, exactly one structured call is made."""
    refs = _built_brief()
    captured = []
    draft = _draft("Momentum is constructive", evidence_ids=[refs[0]["id"]])
    llm = _fake_structured_llm(draft, captured)

    record = extract_opening_claims(llm, "prompt", refs, analyst="bull")

    assert record["mode"] == "structured"
    assert [route for route, _ in captured] == ["structured"]
    assert llm.invoke.call_count == 0
    assert len(record["accepted"]) == 1


def test_structured_unsupported_uses_one_text_call():
    """Explicitly unsupported structured output is decided before one text call."""

    class _Unsupported:
        def with_structured_output(self, schema):
            raise NotImplementedError("not supported")

    captured = []
    refs = _built_brief()
    reply = (
        '{"claims": [{"text": "Momentum", "kind": "fact", "priority": "high", '
        f'"evidence_ids": ["{refs[0]["id"]}"]}}]}}'
    )
    llm = _Unsupported()
    llm.invoke = lambda prompt: (captured.append(prompt) or AIMessage(content=reply))

    record = extract_opening_claims(llm, "prompt", refs, analyst="bull")

    assert record["mode"] == "text"
    assert len(captured) == 1
    assert record["original_reply"] == reply
    assert len(record["accepted"]) == 1


def test_malformed_structured_reply_rejected_without_second_call():
    """A malformed structured reply is a rejection after the single call."""
    refs = _built_brief()
    captured = []

    class _Malformed:
        def __init__(self):
            self.text_calls = 0

        def with_structured_output(self, schema):
            structured = MagicMock()
            structured.invoke.side_effect = lambda prompt: (
                captured.append(("structured", prompt))
                or {"claims": [{"text": "no kind", "priority": "high"}]}
            )
            return structured

        def invoke(self, prompt):  # must never be called
            self.text_calls += 1
            captured.append(("text", prompt))
            return AIMessage(content="never")

    llm = _Malformed()
    record = extract_opening_claims(llm, "prompt", refs, analyst="bull")

    assert record["accepted"] == []
    assert record["rejected"][0]["reason"] == "malformed_structured_reply"
    assert record["original_reply"]  # raw reply is retained for audit
    assert [route for route, _ in captured] == ["structured"]
    assert llm.text_calls == 0


def test_structured_invoke_output_parser_exception_rejected_one_call():
    """Invoke raising OutputParserException -> rejection, raw reply, one call.

    The structured mode is already chosen, so a parse failure at invoke is
    recorded as ``malformed_structured_reply`` with the raw reply carried by the
    exception; there is no second (text) model request.
    """
    from langchain_core.exceptions import OutputParserException

    refs = _built_brief()
    captured = []
    raw = "model returned this unparseable payload"

    class _ParserFails:
        def __init__(self):
            self.text_calls = 0

        def with_structured_output(self, schema):
            structured = MagicMock()

            def _invoke(prompt):
                captured.append(("structured", prompt))
                raise OutputParserException("bad json", llm_output=raw)

            structured.invoke.side_effect = _invoke
            return structured

        def invoke(self, prompt):  # must never be called
            self.text_calls += 1
            captured.append(("text", prompt))
            return AIMessage(content="never")

    llm = _ParserFails()
    record = extract_opening_claims(llm, "prompt", refs, analyst="bull")

    assert record["accepted"] == []
    assert record["rejected"][0]["reason"] == "malformed_structured_reply"
    assert record["original_reply"] == raw
    # Exactly one model call, structured only; no text fallback.
    assert [route for route, _ in captured] == ["structured"]
    assert llm.text_calls == 0


def test_unparseable_text_reply_rejected():
    """A non-JSON text reply is rejected as unparseable, with the reply kept."""
    class _Unsupported:
        def with_structured_output(self, schema):
            raise NotImplementedError

    captured = []

    llm = _Unsupported()
    llm.invoke = lambda prompt: (
        captured.append(prompt) or AIMessage(content="not json at all")
    )

    record = extract_opening_claims(llm, "prompt", _built_brief(), analyst="bull")
    assert record["accepted"] == []
    assert record["rejected"][0]["reason"] == "unparseable_text_reply"
    assert record["original_reply"] == "not json at all"
    assert len(captured) == 1


# --- D. Fail-closed: runtime exceptions propagate --------------------------


@pytest.mark.parametrize(
    "exc",
    [TimeoutError("slow"), ConnectionError("down"), RuntimeError("boom"),
     NotImplementedError("invoke refused")],
    ids=["timeout", "connection", "runtime", "not-implemented"],
)
def test_runtime_exception_propagates(exc):
    """A runtime error from the model call propagates unchanged (no swallow).

    ``NotImplementedError`` raised *by invoke* (structured mode already chosen)
    must propagate too: there is no text fallback once the structured call has
    started.
    """
    class _Boom:
        def with_structured_output(self, schema):
            structured = MagicMock()
            structured.invoke.side_effect = exc
            return structured

        def invoke(self, prompt):  # must never be called
            raise AssertionError("text route must not run after a runtime error")

    with pytest.raises(type(exc)):
        extract_opening_claims(_Boom(), "prompt", _built_brief(), analyst="bull")


# --- E. Both researchers: actual prompts and state updates -----------------


def test_bull_and_bear_write_claim_records_with_raw_reply():
    """Both researchers record their claims and keep the raw reply for audit."""
    captured = []
    refs = _built_brief()
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    bull_llm = _fake_structured_llm(
        _draft("RSI 58 — Bull raw reply", evidence_ids=[market_id]), captured
    )
    bear_llm = _fake_structured_llm(
        _draft("RSI 58 — Bear raw reply", evidence_ids=[market_id]), captured
    )

    with run_config({"research_enabled": True}):
        result = _compiled_debate(bull_llm, bear_llm).invoke(_base_state())

    records = result["research_state"]["claim_records"]
    by_analyst = {record["analyst"]: record for record in records}
    assert set(by_analyst) == {"bull", "bear"}
    # The raw completed reply is retained for audit for both researchers.
    assert "Bull raw reply" in by_analyst["bull"]["original_reply"]
    assert "Bear raw reply" in by_analyst["bear"]["original_reply"]
    assert by_analyst["bull"]["accepted"][0]["id"].startswith("bull-claim-")
    assert by_analyst["bear"]["accepted"][0]["id"].startswith("bear-claim-")


def test_invalid_claims_absent_from_accepted_for_both():
    """An invalid claim from either researcher is rejected, not accepted."""
    captured = []
    refs = _built_brief()
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")

    def _two_claims(model_valid):
        return {
            "claims": [
                model_valid,
                {"text": "invalid", "kind": "fact", "priority": "high",
                 "evidence_ids": ["bogus_report:1-2"]},
            ]
        }

    # A checkable, consistent RSI fact (the market report states RSI 58).
    valid = {"text": "The RSI was 58", "kind": "fact", "priority": "high",
             "evidence_ids": [market_id]}

    bull_llm = _fake_structured_llm(_two_claims(valid), captured)
    bear_llm = _fake_structured_llm(_two_claims(valid), captured)

    with run_config({"research_enabled": True}):
        result = _compiled_debate(bull_llm, bear_llm).invoke(_base_state())

    records = {r["analyst"]: r for r in result["research_state"]["claim_records"]}
    for analyst in ("bull", "bear"):
        accepted_texts = [c["text"] for c in records[analyst]["accepted"]]
        assert accepted_texts == ["The RSI was 58"]
        assert "invalid" not in accepted_texts
        assert any(
            r["reason"] == "unknown_evidence_id" for r in records[analyst]["rejected"]
        )


def test_one_invocation_per_opening():
    """Each enhanced opening makes exactly one model invocation."""
    captured = []
    refs = _built_brief()
    draft = _draft("a fact", evidence_ids=[refs[0]["id"]])
    bull_llm = _fake_structured_llm(draft, captured)
    bear_llm = _fake_structured_llm(draft, captured)

    with run_config({"research_enabled": True}):
        _compiled_debate(bull_llm, bear_llm).invoke(_base_state())

    assert len(captured) == 2
    assert [route for route, _ in captured] == ["structured", "structured"]


def test_disabled_path_writes_no_claim_records():
    """With research_enabled off, no claim records and no brief/invocation change."""
    captured = []
    llm = _fake_structured_llm(_draft("unused"), captured, text="plain")
    with run_config({"research_enabled": False}):
        result = _compiled_debate(llm, llm).invoke(_base_state())

    assert "claim_records" not in (result.get("research_state") or {})
    # The disabled path calls the plain model once per researcher, no structured.
    assert [route for route, _ in captured] == ["text", "text"]
    for _route, prompt in captured:
        assert "id=" not in prompt


# --- F. Opening-only gating over two rounds (S2-S-1 regression) -------------


def _two_round_claim_fakes(captured, refs):
    """Bull and Bear structured fakes for a two-round (four-turn) debate.

    Each researcher's structured reply is a distinct claim so a duplicate
    opening record would produce a visible duplicate id.
    """
    market_id = next(ref["id"] for ref in refs if ref["report"] == "market_report")
    bull_llm = _fake_structured_llm(
        _draft("Bull opening claim", evidence_ids=[market_id]), captured
    )
    bear_llm = _fake_structured_llm(
        _draft("Bear opening claim", evidence_ids=[market_id]), captured
    )
    return bull_llm, bear_llm


def _compiled_two_round_claims(captured, refs):
    from tradingagents.graph.conditional_logic import ConditionalLogic

    bull_llm, bear_llm = _two_round_claim_fakes(captured, refs)
    logic = ConditionalLogic(max_debate_rounds=2, max_risk_discuss_rounds=1)

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(bull_llm))
    graph.add_node("Bear Researcher", create_bear_researcher(bear_llm))
    graph.add_edge(START, "Bull Researcher")
    graph.add_conditional_edges(
        "Bull Researcher",
        logic.should_continue_debate,
        {"Bull Researcher": "Bull Researcher", "Bear Researcher": "Bear Researcher",
         "Research Manager": END},
    )
    graph.add_conditional_edges(
        "Bear Researcher",
        logic.should_continue_debate,
        {"Bull Researcher": "Bull Researcher", "Bear Researcher": "Bear Researcher",
         "Research Manager": END},
    )
    return graph.compile()


def test_one_opening_claim_record_per_researcher_over_two_rounds():
    """Four turns (openings + one cross round) -> openings once, unique claim ids."""
    captured = []
    refs = _built_brief()
    with run_config({"research_enabled": True, "research_max_cross_rounds": 1}):
        result = _compiled_two_round_claims(captured, refs).invoke(_base_state())

    assert result["investment_debate_state"]["count"] == 4
    research_state = result["research_state"]
    # Each researcher opens exactly once across the debate.
    openings = [o["analyst"] for o in research_state["openings"]]
    assert openings.count("bull") == 1
    assert openings.count("bear") == 1
    # Every turn records claims; turn-aware ids keep them unique across the debate.
    def _all_ids(record):
        return [
            c["id"]
            for bucket in ("accepted", "duplicates", "discussion", "unresolved")
            for c in record.get(bucket, [])
        ]

    claim_ids = [i for record in research_state["claim_records"] for i in _all_ids(record)]
    assert claim_ids, "each turn must produce at least one recorded claim"
    assert len(claim_ids) == len(set(claim_ids)), f"duplicate claim ids: {claim_ids}"
    # Opening ids keep the original ``{analyst}-claim-NN`` shape; cross ids are
    # round-prefixed (``{analyst}-r1-claim-NN``).
    assert any(i.startswith("bull-claim-") for i in claim_ids)
    assert any(i.startswith("bull-r1-claim-") for i in claim_ids)


# --- G. Text-mode prompt carries explicit JSON instructions -----------------


def test_text_route_prompt_contains_json_claims_instructions():
    """A researcher in text mode sends the JSON claims envelope instructions."""
    from tradingagents.agents.research_support.claims import TEXT_CLAIMS_INSTRUCTIONS

    captured = []

    class _Unsupported:
        def with_structured_output(self, schema):
            raise NotImplementedError("no native structured output")

        def invoke(self, prompt):
            captured.append(prompt)
            return AIMessage(content='{"claims": []}')

    # Bind-unavailable at bind time -> text route before any structured call.
    llm = _Unsupported()

    graph = StateGraph(AgentState)
    graph.add_node("Bull Researcher", create_bull_researcher(llm))
    graph.add_node("Bear Researcher", create_bear_researcher(_Unsupported()))
    graph.add_edge(START, "Bull Researcher")
    graph.add_edge("Bull Researcher", "Bear Researcher")
    graph.add_edge("Bear Researcher", END)
    with run_config({"research_enabled": True}):
        graph.compile().invoke(_base_state())

    assert captured, "text route must have invoked the model"
    prompt = captured[0]
    # The actual prompt sent instructs the JSON claims envelope and each field.
    assert TEXT_CLAIMS_INSTRUCTIONS in prompt
    assert '"claims"' in prompt
    for field in ('"text"', '"kind"', '"priority"', '"evidence_ids"'):
        assert field in prompt


# --- H. Technical fallback recorded at the text-path selection point --------


def _assert_one_unsupported_record(records, analyst):
    assert len(records) == 1
    event = records[0]
    assert event["component"] == analyst
    assert event["operation"] == "extract_opening_claims"
    assert event["from_target"] == "structured"
    assert event["to_target"] == "text"
    assert event["reason_category"] == "structured_unsupported"
    assert event["guarantee_degraded"] is True


@pytest.mark.parametrize("analyst", ["bull", "bear"])
def test_unsupported_records_one_switch_and_one_invocation(analyst):
    """Explicitly unsupported structured output records one fallback and one call."""
    refs = _built_brief()
    calls = []
    reply = (
        '{"claims": [{"text": "Momentum", "kind": "fact", "priority": "high", '
        f'"evidence_ids": ["{refs[0]["id"]}"]}}]}}'
    )

    class _Unsupported:
        def with_structured_output(self, schema):
            raise NotImplementedError("no native structured output")

        def invoke(self, prompt):
            calls.append(prompt)
            return AIMessage(content=reply)

    records = []
    with fallback_recording_scope(records.append):
        record = extract_opening_claims(
            _Unsupported(), "prompt", refs, analyst=analyst
        )

    assert record["mode"] == "text"
    assert len(record["accepted"]) == 1
    assert len(calls) == 1
    _assert_one_unsupported_record(records, analyst)


@pytest.mark.parametrize("analyst", ["bull", "bear"])
def test_successful_structured_output_records_no_fallback(analyst):
    """A successful native structured call selects no text path and records nothing."""
    refs = _built_brief()
    captured = []
    llm = _fake_structured_llm(
        _draft("Momentum", evidence_ids=[refs[0]["id"]]), captured
    )

    records = []
    with fallback_recording_scope(records.append):
        record = extract_opening_claims(llm, "prompt", refs, analyst=analyst)

    assert record["mode"] == "structured"
    assert [route for route, _ in captured] == ["structured"]
    assert records == []


@pytest.mark.parametrize("analyst", ["bull", "bear"])
def test_native_invocation_runtime_error_records_no_fallback(analyst):
    """A runtime error on the native call propagates and records no switch."""
    refs = _built_brief()
    error = RuntimeError("boom")

    class _Boom:
        def with_structured_output(self, schema):
            structured = MagicMock()
            structured.invoke.side_effect = error
            return structured

        def invoke(self, prompt):  # must never be called
            raise AssertionError("text route must not run after a runtime error")

    records = []
    with fallback_recording_scope(records.append), pytest.raises(RuntimeError) as caught:
        extract_opening_claims(_Boom(), "prompt", refs, analyst=analyst)

    assert caught.value is error
    assert records == []


@pytest.mark.parametrize("analyst", ["bull", "bear"])
def test_malformed_native_reply_is_rejection_without_extra_request(analyst):
    """A malformed native reply is a content rejection; no extra request or switch."""
    refs = _built_brief()
    captured = []

    class _Malformed:
        def with_structured_output(self, schema):
            structured = MagicMock()
            structured.invoke.side_effect = lambda prompt: (
                captured.append(("structured", prompt))
                or {"claims": [{"text": "no kind", "priority": "high"}]}
            )
            return structured

        def invoke(self, prompt):  # must never be called
            captured.append(("text", prompt))
            return AIMessage(content="never")

    records = []
    with fallback_recording_scope(records.append):
        record = extract_opening_claims(_Malformed(), "prompt", refs, analyst=analyst)

    assert record["mode"] == "structured"
    assert record["accepted"] == []
    assert record["rejected"][0]["reason"] == "malformed_structured_reply"
    assert [route for route, _ in captured] == ["structured"]
    assert records == []
