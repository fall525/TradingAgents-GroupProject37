# Invariant Register — Analyst Layer (Stage 1)

> Every invariant must state: the rule, its enforcing component, its verification, and a **concrete fallback action** if violated (not "fix the bug").
> This register covers Stage 1 only; other stages append their own entries.

## INV-AN-1 Report text is never modified by this layer

- **Statement**: Guardrails shall not modify the contents of `state["market_report"]`, `state["sentiment_report"]`, `state["news_report"]`, or `state["fundamentals_report"]`; all four remain byte-identical.
- **Requirement**: REQ-INV-001
- **Enforcing component**: `tradingagents/guardrails/wrap.py` (only appends `analyst_quality`; never touches report fields); `agents/analysts/*` (original return keys unchanged)
- **Verification**: `test/offline/test_guardrails_integration.py` asserts byte equality before/after wrapping; the existing `test_structured_agents.py` / `test_graph_end_to_end.py` pass
- **Fallback on violation**: run with `GUARDRAILS_ENABLED=false` (wrapper passthrough restores baseline behaviour), revert the wrapper change, and re-design the check trigger

## INV-AN-2 Export surface is preserved

- **Statement**: `market/news/fundamentals_analyst.TOOLS`, `turn.WRAP_UP`, `create_*_analyst(llm)`, and `take_turn(prompt, llm, tools, messages)` keep their names, types, and signatures.
- **Requirement**: REQ-INV-002
- **Enforcing component**: the export surface of the four analyst files and `turn.py`; consumed by `graph/analyst_execution.py` and `graph/setup.py`
- **Verification**: `test/offline/test_analyst_execution.py`, `test_structured_agents.py`, `test_post_screen.py`, `test_graph_end_to_end.py` all pass
- **Fallback on violation**: revert the analyst/`turn.py` change (keep the guardrails package), restore the export surface, and re-integrate

## INV-AN-3 Analyst runtime exceptions are not absorbed (fail-closed)

- **Statement**: Exceptions raised by analyst nodes propagate unchanged; this layer does not create degraded reports, swallow exceptions, or convert them into `G-*` findings.
- **Requirement**: REQ-INV-003
- **Enforcing component**: `guardrails/wrap.py` (does not catch inner exceptions); `turn.py` (does not change exception semantics)
- **Verification**: `test/offline/test_guardrails_fail_closed.py` asserts the same exception type propagates and no envelope for that analyst appears
- **Fallback on violation**: remove the catching logic or set `GUARDRAILS_ENABLED=false` (the baseline has no catch), then re-run the offline suite

## INV-AN-4 render never raises

- **Statement**: `render_quality_summary` returns a string for any input; no quality data returns an empty string.
- **Requirement**: REQ-INV-004
- **Enforcing component**: `guardrails/render.py` (internal try/except and type guards)
- **Verification**: `test/offline/test_guardrails_render_envelope.py` covers None / empty dict / malformed envelope
- **Fallback on violation**: disable injection (downstream treats absence as unknown — the safe default) and revert the render change

## INV-AN-5 Quality keys are stable and read-only

- **Statement**: `analyst_quality` keys are limited to `market / sentiment / news / fundamentals` (`social` -> `sentiment`); downstream treats the dict as read-only.
- **Requirement**: REQ-INV-005
- **Enforcing component**: `guardrails/envelope.py` (key constants on the write side); downstream adapters (read-only)
- **Verification**: `test/offline/test_guardrails_integration.py` asserts the key set and the mapping; code review confirms downstream does not write
- **Fallback on violation**: drop the conflicting entry and treat it as `unknown`; revert the write-side key change

## INV-AN-6 analyst_quality merges under parallel writes

- **Statement**: parallel writes from the four analysts must not lose keys; the state channel has a merge reducer and the subgraph export whitelist includes the key.
- **Requirement**: REQ-INV-006
- **Enforcing component**: `agents/state.py` (`_merge_analyst_quality`); `graph/setup.py` (`_analyst_graph` output schema)
- **Verification**: `test/offline/test_guardrails_integration.py` asserts all four keys after a full graph run
- **Fallback on violation**: inspect the reducer and whitelist; if the cause cannot be isolated, switch to Option B in ADR-002 §2 (in-process registry) and update the ADR

## INV-AN-7 Missing data must not be presented as healthy

- **Statement**: a dimension with `status=missing` is rendered as UNKNOWN/missing, the block contains the corresponding RULES line, and downstream never infers health from an absent block.
- **Requirement**: REQ-INV-007
- **Enforcing component**: `guardrails/render.py` (deterministic rendering rules)
- **Verification**: `test/offline/test_guardrails_render_envelope.py` asserts the missing presentation and the RULES line
- **Fallback on violation**: disable injection (downstream treats it as unknown) and revert the rendering change

## INV-AN-8 Rendered summary faithfully reflects the envelope

- **Statement**: each rendered row's status equals the envelope status, each flag corresponds to a finding of severity >= warn, and no report content is embedded.
- **Requirement**: REQ-INV-008
- **Enforcing component**: `guardrails/render.py` (deterministic rendering rules)
- **Verification**: `test/offline/test_guardrails_render_envelope.py` asserts status/flag fidelity and the absence of report text
- **Fallback on violation**: disable injection (downstream treats it as unknown) and revert the rendering change

# Stage 4 invariants

## INV-S4-1 Stage 4 cannot authorize execution

- **Statement**: any Stage 3 handoff with execution_authorized=true is rejected.
- **Requirement**: REQ-INV-009
- **Enforcing component**: src/tradingagents/portfolio_review/handoff.py
- **Verification**: test/offline/test_stage4_full.py
- **Fallback on violation**: block the handoff and stop account application until the handoff contract is corrected and reviewed.

## INV-S4-2 Decision records retain the numerical basis

- **Statement**: a persisted DecisionRecord retains the complete account snapshot, sizing rule, limits, approval quantities, status and source handoff used for the decision.
- **Requirement**: REQ-FR-021
- **Enforcing component**: `src/tradingagents/portfolio_review/records.py` (`DecisionRecord`, `RecordStore`)
- **Verification**: `test/offline/test_pm_records_memory.py` checks lossless decimal serialization and idempotent record replay.
- **Fallback on violation**: reject the record and obtain a fresh approval from the current snapshot.

## INV-S4-3 Historical memory is time-bounded and reduction-only

- **Statement**: only ACCEPTED reviews available by the candidate's `as_of` date can influence a later candidate. A suggestion preserves direction, never increases quantity and remains within the caller's hard limit.
- **Requirement**: REQ-INV-021
- **Enforcing component**: `src/tradingagents/portfolio_review/memory.py` (`admit_review`, `suggest_reduction`)
- **Verification**: `test/offline/test_pm_records_memory.py` covers duplicate admission, future-review exclusion and adverse same-direction reduction.
- **Fallback on violation**: ignore the historical suggestion and run the ordinary deterministic approval.
