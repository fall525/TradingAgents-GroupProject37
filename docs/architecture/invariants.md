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

## Stage 5 — Baseline, Run Audit and Reliability Invariants

### INV-S5-1 Runtime failure cannot become a valid decision

- **Statement**: A failed model/Graph or missing valid final decision must not create default BUY, SELL, Hold or success.
- **Requirement**: `REQ-INV-022`; related `REQ-FR-025`, `REQ-FR-028`.
- **Enforcing component**: `src/tradingagents/agents/structured.py` propagates runtime exceptions; `src/cli/run.py` validates final decisions and outcomes; `src/cli/audit.py` records actual status.
- **Verification**: `test/offline/test_m1_reliability.py` checks runtime failures never enter free-text; `test/offline/test_m2_audit.py` checks failed/review_required; `test/offline/test_cli_memory_log.py` checks invalid outcomes do not persist successful decisions or clean recoverable checkpoints.
- **Response to violation**: Stop treating the run as valid. Preserve the exception and existing checkpoint; restore validation before successful persistence and rerun negative injections. Investigate polluted historical logs separately without automatically overwriting them.

### INV-S5-2 Audit failure cannot change the business outcome

- **Statement**: Audit Scope, fallback-recorder and Audit-write failures must preserve the Graph return, business outcome and original runtime exception.
- **Requirement**: `REQ-INV-023`; related `REQ-FR-026`, `REQ-FR-027`.
- **Enforcing component**: AuditSession write isolation, reliability recorder isolation and independent CLI terminal classification.
- **Verification**: `test/offline/test_m2_audit.py` injects file-write failures and compares original returns/exceptions; `test/offline/test_m1_reliability.py` checks absent Scopes and recorder faults.
- **Response to violation**: Return the original result or propagate the original exception. Mark incomplete audit_status when writable; otherwise retain available evidence. Isolate the broken observer and rerun observer-failure tests after repair.

### INV-S5-3 Preserve Graph and data contracts

- **Statement**: Stage 5 preserves main Graph order, AgentState Schema, Agent Prompts, `final_trade_decision`, `final_rating`, existing Agent factory signatures and tool return types. Audit/RecoveryBudget are not stored in State or Checkpoint.
- **Requirement**: `REQ-INV-024`; related `ARCH-EA-003`.
- **Enforcing component**: Run-scoped reliability contexts, CLI audit boundary, existing Graph/State definitions and Router return contracts.
- **Verification**: `test/offline/test_graph_end_to_end.py`, `test/offline/test_structured_agents.py`, Router regression and API Diff review of routes, state fields, factories and return types.
- **Response to violation**: Revert the unauthorized Stage 5 wiring while retaining independent Reliability/Audit components. Pause any proposed cross-stage interface change for the team's architecture approval process.

### INV-S5-4 Preserve unknown metrics and correct denominators

- **Statement**: Do not fill unobserved usage, SDK attempts or Pending Alpha with zero; omit no Failed/Interrupted case; exclude Hold from the directional hit-rate denominator.
- **Requirement**: `REQ-INV-025`; related `REQ-FR-022`, `REQ-FR-023`, `REQ-FR-024`.
- **Enforcing component**: `src/tradingagents/baseline.py` missing values, case integrity and directional denominators; separate Audit/Decision Log sources.
- **Verification**: `test/offline/test_baseline.py` covers Pending, unknown usage, failed/interrupted and Hold. Frozen M5 evidence keeps native Pending and derived Resolved in separate fields.
- **Response to violation**: Stop using the incorrect summary. Preserve frozen inputs and regenerate only the read-only summary from the actual cases, settlement states and denominators.

### INV-S5-5 Technical-switch records cannot be duplicated or invented

- **Statement**: Each actual Structured-to-Free-text or Vendor switch has at most one technical fallback record. No switch means no record.
- **Requirement**: `REQ-INV-026`; related `REQ-FR-031`, `REQ-FR-032`.
- **Enforcing component**: `record_fallback()`, shared Structured Helpers, Router and the actual PM free-text boundary.
- **Verification**: `test/offline/test_m1_reliability.py` and `test/offline/test_m2_recovery.py` assert zero without switching and no duplicates. FR-003 tests separately require one complete record for each allowed switch and zero runtime-error fallback.
- **Response to violation**: Stop using incorrect counters without changing the business return/exception. Remove duplicates or false records at the single switching boundary, then rerun negative Structured/Vendor cases.
