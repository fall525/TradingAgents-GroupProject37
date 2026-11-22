# Trace Matrix — Analyst Layer (Stage 1)

> Traceability chain: User Story / Design -> Requirement ID -> Component -> Test (Pass/Fail) -> Monitoring / Evidence.
> IDs follow Appendix M (`REQ-FR / REQ-INV / REQ-COST / REQ-GOV`, `ARCH-EA`); the full registry is `docs/req/requirements.yaml`.
> Status: `approved` (approved, not implemented) / `implemented` / `verified`.

| Requirement ID | Requirement | Enforcing component | Verification (tests/commands) | Runtime monitoring | Status |
|---|---|---|---|---|---|
| REQ-FR-001 | Ledger records data-fetch failures (6 outcome classes) | `guardrails/ledger.py`, `guardrails/wrap.py` | `test/offline/test_guardrails_ledger.py` | `provenance[].outcome` (state + quality JSON) | verified |
| REQ-FR-002 | Failed dimensions are explicitly declared | `guardrails/checks/degradation.py` | `test/offline/test_guardrails_degradation.py` | `findings` (id=D-2) | verified |
| REQ-FR-003 | Failed dimensions carry no directional conclusions | `guardrails/checks/degradation.py` | `test/offline/test_guardrails_degradation.py` | `findings` (id=D-3) | verified |
| REQ-FR-004 | References to never-fetched data are detected | `guardrails/checks/degradation.py`, `guardrails/evidence.py` | `test/offline/test_guardrails_degradation.py`, `test_guardrails_integration.py` | `findings` (id=D-4) | verified |
| REQ-FR-005 | Currency consistency (ID-3) | `guardrails/checks/currency.py`, `guardrails/evidence.py` | `test/offline/test_guardrails_currency.py` | `findings` (id=ID-3) | verified |
| REQ-FR-006 | Envelope contract (12 fields) | `guardrails/envelope.py`, `guardrails/wrap.py` | `test/offline/test_guardrails_render_envelope.py`, `test_guardrails_integration.py` | `state["analyst_quality"]` shape | verified |
| REQ-FR-007 | Summary injection, 5 consumption RULES, configurable threshold (<=300 tokens) | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Whether the block appears in downstream prompts | verified |
| REQ-FR-008 | Quality data persistence | `guardrails/wrap.py` (writer) | `test/offline/test_guardrails_integration.py` | `quality/*.json` files | verified |
| REQ-FR-009 | Ledger records each fetch (tool/args/outcome/vendor chain) | `guardrails/ledger.py` | `test/offline/test_guardrails_ledger.py`, `test_guardrails_integration.py` | `provenance` records | verified |
| REQ-FR-010 | Guardrails disabled is fully inert | `guardrails/wrap.py`, `guardrails/config.py`, `guardrails/render.py` | `test/offline/test_guardrails_disabled.py` | No state key, files or findings | verified |
| REQ-COST-001 | Send-time compaction (15 rounds, >=50% reduction) | `guardrails/context.py`, `agents/analysts/turn.py` | `test/offline/test_guardrails_compaction.py` | Sent message length, digest markers | verified |
| REQ-INV-001 | Report text unchanged | `guardrails/wrap.py` | `test/offline/test_guardrails_integration.py` + existing tests | Byte comparison | verified |
| REQ-INV-002 | Export surface preserved | Analyst files, `turn.py` | `test_analyst_execution.py`, `test_structured_agents.py`, `test_post_screen.py`, `test_graph_end_to_end.py` | Import checks | verified |
| REQ-INV-003 | Fail-closed exceptions | `guardrails/wrap.py` | `test/offline/test_guardrails_fail_closed.py`, `test_guardrails_integration.py` | Exception type propagation | verified |
| REQ-INV-004 | render never raises | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Return type and empty-string behaviour | verified |
| REQ-INV-005 | Quality keys stable and read-only | `guardrails/envelope.py`, `guardrails/render.py` | `test/offline/test_guardrails_integration.py` | State key set | verified |
| REQ-INV-006 | Parallel merge | `agents/state.py`, `graph/setup.py` | `test/offline/test_guardrails_integration.py` | All four keys present | verified |
| REQ-INV-007 | Missing data is not presented as healthy | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | UNKNOWN/RULES in the summary block | verified |
| REQ-INV-008 | Rendered summary faithfully reflects the envelope | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Status/flags match the envelope | verified |
| ARCH-EA-001 | Wiring additive and limited to two files | ADR-002 | Code review + `git diff` | Change scope | verified |
| ARCH-EA-002 | Platform boundary (router / structured helper) frozen | Process | Code review + `git diff` | No files outside the writable set | verified |
| REQ-GOV-001 | Test Approval Gate | Process + `scripts/check_test_approval.py` | Human review checklist + git history + CI gate | Commit ordering | verified |
| REQ-GOV-002 | AI-use log Gate | Process + `scripts/check_ai_use_log.py` | `docs/ai-use-log.yaml` + review checklist + CI gate | Commit batch | verified |
| REQ-GOV-003 | Prompt-change Gate | Process + `scripts/check_semantic_gate.py` | `docs/architecture/evaluation-logbook.md`, `prompts/prompt_v*.yaml`, `test/offline/test_semantic_gate.py` + CI gate | Version records | verified |

## Invariant -> Test

| Invariant | Verification |
|---|---|
| INV-AN-1 report text unchanged (REQ-INV-001) | `test_guardrails_integration.py` (byte-equality assertions) |
| INV-AN-2 export surface preserved (REQ-INV-002) | Four existing test files pass |
| INV-AN-3 fail-closed (REQ-INV-003) | `test_guardrails_fail_closed.py` |
| INV-AN-4 render safety (REQ-INV-004) | `test_guardrails_render_envelope.py` |
| INV-AN-5 key stability (REQ-INV-005) | `test_guardrails_integration.py` |
| INV-AN-6 parallel merge (REQ-INV-006) | `test_guardrails_integration.py` |
| INV-AN-7 missing is not healthy (REQ-INV-007) | `test_guardrails_render_envelope.py` |
| INV-AN-8 summary fidelity (REQ-INV-008) | `test_guardrails_render_envelope.py` |

## Verification Commands

```bash
ruff check --no-cache .
python -m pytest test/offline
python -m pytest test/offline/test_guardrails_integration.py -q
```

## Stage 4 Portfolio Review Traceability

| Requirement ID | Requirement | Enforcing component | Verification | Runtime evidence | Status |
|---|---|---|---|---|---|
| REQ-FR-011 | Deterministic approval | portfolio_review/approval.py, pipeline.py | test_pm_approval.py, test_stage4_full.py | ApprovalResult | implemented |
| REQ-FR-012 | Non-executable handoff | portfolio_review/handoff.py | test_stage4_full.py | Stage3Handoff fingerprint | implemented |
| REQ-FR-013 | Idempotent account application | portfolio_review/account.py | test_stage4_full.py | AccountApplyResult | implemented |
| REQ-FR-014 | Actual/Reference/HOLD review | portfolio_review/review.py | test_stage4_full.py | FutureRunReview | implemented |
| REQ-FR-015 | Memory feedback adapter | portfolio_review/memory.py | test_stage4_full.py | memory_log update | implemented |
| REQ-INV-009 | No execution authorization | portfolio_review/handoff.py | test_stage4_full.py | HandoffError | implemented |
| REQ-FR-021 | Persisted decision/review records and bounded admission | portfolio_review/records.py, review.py, memory.py | test_pm_records_memory.py | RecordStore and AcceptedMemoryStore | implemented |
| REQ-INV-021 | Historical influence is reduction-only and as-of filtered | portfolio_review/memory.py | test_pm_records_memory.py | CandidateResult | implemented |
| Stage 5 S4 fallback | Single PM fallback record | agents/managers/portfolio_manager.py | test_m1_reliability.py | fallback recorder event | implemented |

## Stage 3 requirement index

These central identifiers index the implemented module requirements. The module registry retains the detailed applicability and dependency rules.

| Requirement | Module requirement | Enforcing component | Offline evidence | Runtime monitor |
| --- | --- | --- | --- | --- |
| REQ-FR-016 | S3-F-1 | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py` | Input and proposal validation before committed state |
| REQ-INV-020 | S3-D-1 | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py`, `test/offline/test_stage3_graph.py` | Turn records and risk fingerprint |
| REQ-INV-010 | S3-V-1 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py` | Ballot order and completed debate count |
| REQ-FR-017 | S3-V-2 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_state_integrity.py` | Tally and VOTE_TIE error |
| REQ-INV-011 | S3-Q-1 | `src/tradingagents/agents/stage3_quality.py` | `test/offline/test_stage3_quality.py`, `test/offline/test_stage3_compatibility.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py` | Effective quality and report exclusion |
| REQ-INV-012 | S3-Q-2 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_compatibility.py` | Evidence mode, policy and portfolio review flag |
| REQ-SEC-001 | S3-Q-3 | `src/tradingagents/agents/stage3_quality.py` | `test/offline/test_stage3_compatibility.py` | Envelope validation and explicit absence classification |
| REQ-INV-013 | S3-H-1 | `src/tradingagents/agents/stage3_portfolio.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py`, `test/offline/test_stage3_portfolio.py`, `test/offline/test_stage3_examples.py` | READY control in both routes and FINALIZED valid vote when voting is enabled |
| REQ-FR-018 | S3-O-1 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_compatibility.py` | Evidence Mode, Evidence Quality and Portfolio Review Required sections |
| REQ-INV-014 | S3-R-1 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_graph.py`, `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py` | Saved state, evidence policy and version checks |
| REQ-INV-015 | S3-I-1 | `src/tradingagents/agents/stage3_guard.py` | `test/offline/test_stage3_contract.py`, `test/offline/test_stage3_quality.py`, `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_interfaces.py`, `test/offline/test_stage3_state_integrity.py` | Input, risk, proposal, quality and vote digests |
| REQ-COST-003 | S3-COST-1 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_voting.py`, `test/offline/test_stage3_compatibility.py` | Scripted call counts and deterministic finalizer |
| REQ-INV-016 | S3-SHARED-1 | `tools/apply_stage03.py` | `test/offline/test_stage3_shared_config.py`, `test/offline/test_stage3_patch_portability.py` | Clean-tree applicability check and preservation of independent configuration |
| REQ-INV-017 | S3-AUDIT-1 | `src/tradingagents/agents/stage3_voting.py` | `test/offline/test_stage3_runtime_contract.py`, `test/offline/test_stage3_latest_compatibility.py` | Physical callbacks, optional observation and preserved terminal exceptions |
| REQ-FR-019 | S3-H-2 | `src/tradingagents/agents/stage3_portfolio.py` | `test/offline/test_stage3_approval_bridge.py` | Versioned receiving record and preserved original risk snapshot after manager judgment |
| REQ-INV-018 | S3-A-1 | `src/tradingagents/agents/stage3_approval.py`, `src/tradingagents/portfolio_review/approval.py`, `src/tradingagents/portfolio_review/account.py` | `test/offline/test_stage3_approval_bridge.py`, `test/offline/test_stage4_account_review_boundaries.py`, `test/offline/test_portfolio_approval_boundaries.py` | Completed judgment, matching numerical approval inputs, exact concentration share bounds and a matching accepted disposition when review is required. The 40 added regression cases were approved before implementation and pass locally; source-owner acceptance remains separate. |
| REQ-INV-019 | S3-TEXT-1 | `src/tradingagents/agents/stage3_text.py` | `test/offline/test_stage3_content_blocks.py` | Visible-text extraction, nonblank replies and explicit-action validation before commitment |
| REQ-FR-020 | S3-E2E-1 | `src/tradingagents/agents/stage3_approval.py` | `test/offline/test_stage3_full_pipeline.py` | Four analyst outputs, retained receipt, separate simulated approval and audit events across graph and CLI entry points |

### Stage 3 regression coverage

| Requirement | Test file | Observed behavior under test |
|---|---|---|
| REQ-FR-016 (S3-F-1) | `test/offline/test_stage3_content_blocks.py` | The free-text Trader preserves the proposed action in the prompt's Markdown list format. Conflicting, unsupported or empty explicit declarations stop the turn before commitment. |
| REQ-INV-018 (S3-A-1) | `test/offline/test_stage3_approval_bridge.py` | An unsupported quoted pair or empty normalized symbol cannot receive a stock quantity or review binding. The graph leaves a pre-existing simulated ledger intact. Share-class and regional stock controls retain their approvals. |

## Stage 5 — Baseline, Run Audit and Reliability Traceability

| Requirement ID | Requirement | Enforcing component | Verification | Runtime monitoring | Status |
|---|---|---|---|---|---|
| REQ-FR-022 | Six-case identities and configuration (BAS-001) | Frozen Manifest, `src/tradingagents/baseline.py` | `test/offline/test_baseline.py`; published six-case Manifest. A case settles without Alpha or paired Alpha delta unless the case key, the rating and the body all pass on one Decision Log entry; missing or unsupported evidence is `unverifiable`, a body disagreement is `log_mismatch`. A differing Audit configuration is recorded as `config_mismatches`/`config_unverifiable` and excluded from the comparable aggregate through `comparable`/`not_comparable_reasons`. | Case/run IDs, configuration, completeness, `decision_link`, `config_status` | implemented |
| REQ-FR-023 | Read-only aggregation and case_id pairing (BAS-001) | `src/tradingagents/baseline.py` | `test/offline/test_baseline.py`: repeatability, no external calls, exact pairing | Three outputs; missing cases | implemented |
| REQ-FR-024 | Four outcomes and runtime/decision-quality metrics (BAS-001) | `src/tradingagents/baseline.py` | `test/offline/test_baseline.py`: status, usage, duration, Pending, Hold, Alpha. A case that is `unverifiable` or `log_mismatch` keeps its real terminal outcome and duration/usage but contributes no Alpha and no paired Alpha delta, so the Mean Alpha denominator only counts fully verified settlements. | Outcome counts, coverage, P50, directional metrics, Mean Alpha | implemented |
| REQ-FR-025 | Four CLI terminal outcomes (AUD-001) | `src/cli/run.py`, `src/cli/audit.py` | `test/offline/test_m2_audit.py`, `test/offline/test_cli_commands.py` | Audit status and final_rating | verified |
| REQ-FR-026 | Redacted observable metrics (AUD-001) | Audit, stats handler, reliability | `test/offline/test_m2_audit.py`: whitelist, redaction, missing usage | Calls, known tokens, usage coverage, errors and fallback | verified |
| REQ-FR-027 | Atomic JSON and same-source Markdown (AUD-001) | AuditSession and CLI | `test/offline/test_m2_audit.py`: injected writes, atomic replace, consistency | status, audit_status, files | verified |
| REQ-FR-028 | Classification and safe FailureInfo (FR-001) | `src/tradingagents/reliability.py` | `test/offline/test_m1_reliability.py`, `test/offline/test_m2_recovery.py` | ErrorCategory, safe_message, retry/fallback eligibility | verified |
| REQ-FR-029 | Request timeout and runtime propagation (FR-002) | Configuration, Factory, Structured Helper | `test/offline/test_m1_reliability.py`, `test/offline/test_structured_agents.py` | Timeout settings, runtime failures, forbidden free-text calls | verified |
| REQ-FR-030 | Bounded idempotent-read retry (FR-002) | RecoveryBudget and Router | `test/offline/test_m2_recovery.py`, `test/offline/test_vendor_routing.py` | Shared allowance, extra calls, exhaustion | verified |
| REQ-FR-031 | Restricted Structured-to-Free-text switch (FR-003) | Helper, actual PM branch, record_fallback | `test/offline/test_m1_reliability.py`, including PM local-node cases | Actual calls, recorder count, forbidden fallback | implemented |
| REQ-FR-032 | Configured Vendor fallback (FR-003) | Router and reliability | `test/offline/test_m2_recovery.py`, `test/offline/test_vendor_routing.py` | Vendor provenance, actual switches, exhaustion | verified |
| REQ-INV-022 | Failure cannot fabricate success (INV-S5-1) | Structured Helper and CLI | `test/offline/test_m1_reliability.py`, `test/offline/test_m2_audit.py`, `test/offline/test_cli_memory_log.py` | Failed outcomes, Decision Log/checkpoint effects | verified |
| REQ-INV-023 | Observer failure preserves business (INV-S5-2) | AuditSession and recorder | `test/offline/test_m2_audit.py`, `test/offline/test_m1_reliability.py` | Business outcome and observable audit_status | verified |
| REQ-INV-024 | Preserve Graph/State/interfaces (INV-S5-3) | Reliability Scope, CLI, existing Graph/State | `test/offline/test_graph_end_to_end.py`; protected API Diff | Unauthorized fields, signatures or routing changes | verified |
| REQ-INV-025 | Unknown/Pending/Hold denominators (INV-S5-4) | Baseline aggregator | `test/offline/test_baseline.py`: unknown usage, Pending, case counts and directional denominators, plus regressions where a same-key entry carries another rating, an entry is borrowed from another case key, a generic body is shared across cases and a decision ends with a newline. An unverified or mismatched settlement leaves Alpha empty rather than borrowing one. | Unknown usage, Pending, case counts and directional denominators | implemented |
| REQ-INV-026 | At most one actual-switch record (INV-S5-5) | Recorder, Helper, Router and PM | `test/offline/test_m1_reliability.py`, `test/offline/test_m2_recovery.py` | Duplicates and records without switching | implemented |
| ARCH-EA-003 | Reliability dependencies and CLI-owned audit | Reliability and AuditSession | `test/offline/test_m1_reliability.py`, `test/offline/test_m2_audit.py`; import review | Reverse imports and unexpected Python API Audit | verified |

### Stage 5 invariant-to-test mapping

| Invariant | Verification |
|---|---|
| INV-S5-1 (REQ-INV-022) | M1 exception propagation; M2 failed outcomes; CLI invalid-decision persistence negatives |
| INV-S5-2 (REQ-INV-023) | Audit write-failure returns/exceptions; recorder isolation |
| INV-S5-3 (REQ-INV-024) | Full-Graph and Structured tests; protected API Diff |
| INV-S5-4 (REQ-INV-025) | Unknown usage, Pending, failed/interrupted and Hold fixtures |
| INV-S5-5 (REQ-INV-026) | No-switch zero records; no duplicate switch records; FR-003 separately checks completeness |

```bash
ruff check --no-cache .
python -m pytest test/offline
python -m pytest -q test/offline/test_m1_reliability.py test/offline/test_m2_recovery.py test/offline/test_m2_audit.py test/offline/test_baseline.py
```

These statuses retain the supplied implementation/verification classification. The documentation-alignment run has separate dated validation results; historical test counts are not current-suite totals. The extended published Original Manifest is not accepted by the native strict reader; Candidate comparison has not been executed.

## Stage 2 — Bull/Bear Research and Research Manager Traceability

| Requirement | Module requirement | Enforcing component | Offline evidence | Runtime monitor |
| --- | --- | --- | --- | --- |
| REQ-INV-027 | S2-X1-01..04, S2-X1-06 | `src/tradingagents/agents/research_support/quality.py` | `test/offline/test_research_quality.py`, `test/offline/test_research_quality_integration.py` | Quality verdict (`excluded`/`unverified`/`supporting`/`evidence`) & report byte equality |
| REQ-SEC-002 | S2-X1-05 | `src/tradingagents/agents/research_support/quality.py` (`_identity_verdict`) | `test/offline/test_research_quality.py`, `test/offline/test_research_brief_reuse_validation.py` | Envelope schema/analyst/symbol/date/report_md mismatch count |
| REQ-INV-028 | S2-B-1 (date filter) | `src/tradingagents/agents/research_support/research_state.py` (`filter_future_passages`) | `test/offline/test_research_state.py`, `test/offline/test_research_fact_check.py` | Masked future span check in original coordinates |
| REQ-INV-029 | S2-R-1 | `src/tradingagents/agents/researchers/{bull,bear}_researcher.py`, `research_support/research_state.py` (`validate_research_state`) | `test/offline/test_research_brief_reuse_validation.py` | Pre-LLM `snapshot_id`, evidence copy & quality eligibility assertions |
| ARCH-EA-004 | S2-NF-10, S2-X1-07, S2-X3-06 | `agents/research_support/manager_plan.py`, `agents/state.py`, `graph/{conditional_logic,trading_graph}.py` | `test/offline/test_research_enabled.py`, `test/offline/test_stage2_manager_acceptance.py` | Isolated internal schemas & `RESEARCH_SCHEMA_VERSION` checkpoint signature |
| REQ-INV-032 | S2-COMP-1 | `graph/conditional_logic.py`, `agents/researchers/*.py`, `agents/managers/research_manager.py` | `test/offline/test_research_enabled.py`, `test/offline/test_stage3_full_pipeline.py` | `research_enabled` flag & baseline signature preservation |
| REQ-FR-033 | S2-X1-08, S2-B-1, S2-O-1 | `agents/research_support/research_state.py`, `agents/researchers/{bull,bear}_researcher.py` | `test/offline/test_research_state.py`, `test/offline/test_research_quality_integration.py` | `snapshot_id`, single `openings` registration & quality summary injection |
| REQ-FR-034 | S2-C-1 | `agents/research_support/claims.py`, `agents/research_support/fact_check.py` | `test/offline/test_research_claims.py`, `test/offline/test_research_fact_check.py` | `claim_records.rejected` & per-turn single-call guard |
| REQ-FR-035 | S2-L-1, S2-D-1 | `agents/research_support/claims.py` (`validate_claim_limits`, `normalize_claim_text`) | `test/offline/test_research_claims_limits.py`, `test/offline/test_research_claims_duplicates.py`, `test/offline/test_research_claims_counts.py` | `unique_evidence_ids`, `total_citations`, `duplicates` audit records |
| REQ-FR-036 | S2-T-1, S2-H-1, S2-P-1 | `agents/research_support/research_state.py`, `graph/conditional_logic.py` | `test/offline/test_research_cross_rounds.py`, `test/offline/test_research_assignment.py`, `test/offline/test_research_assignment_structured.py`, `test/offline/test_research_cross_prompt.py`, `test/offline/test_research_cross_prompt_regressions.py` | `expected_actor`, `cross_rounds`, `assignments`, `assignment_responses`, `pending_claims` |
| REQ-FR-037 | S2-M-1, S2-M-2, S2-M-3 | `agents/research_support/{manager_plan,manager_validation}.py` | `test/offline/test_research_manager_evidence.py`, `test/offline/test_research_manager_disposition.py`, `test/offline/test_research_manager_direction.py` | `manager_requirements.disposition_claim_ids` & rating↔action check |
| REQ-INV-030 | S2-M-4, S2-X3-01..05 | `agents/managers/research_manager.py`, `agents/research_support/manager_plan.py` | `test/offline/test_stage2_manager_acceptance.py`, `test/offline/test_research_manager_disposition.py` | <=2 Manager call budget, CR-normalized 3-section validator & programmatic Hold |
| REQ-INV-031 | S2-X5-01..06, S2-F-1 | `agents/managers/research_manager.py`, `agents/research_support/claims.py` | `test/offline/test_stage2_manager_acceptance.py`, `test/offline/test_research_claims.py` | Stage 5 `record_fallback` (technical only) vs unchanged exception propagation |
| REQ-COST-004 | S2-NF-04 | Deferred — Stage 5 baseline aggregator compare run | `docs/debt-register.md` (`DEBT-011`) | `StatsSnapshot.tokens_in` / `tokens_out` / elapsed p50 |

### Stage 2 invariant-to-test and regression mapping

| Invariant / Requirement | Test file | Observed behavior under test |
|---|---|---|
| INV-S2-1 (`REQ-INV-027`, `REQ-SEC-002`) | `test/offline/test_research_quality.py`, `test/offline/test_research_quality_integration.py` | Readable `severity=error` finding excludes the report regardless of malformed siblings; identity mismatch excludes envelope; Stage 1 reports and `analyst_quality` remain byte-unmodified. |
| INV-S2-2 / `REQ-FR-034..035` | `test/offline/test_research_fact_check.py`, `test/offline/test_research_claims_{limits,duplicates,counts}.py` | Coordinate-level future-passage masking; per-observation date binding, unit/negation/residual checks; duplicates/over-budget isolation and separate unique vs total citation counts. |
| INV-S2-3 / `REQ-FR-036` | `test/offline/test_research_brief_reuse_validation.py`, `test/offline/test_research_cross_rounds.py`, `test/offline/test_research_cross_prompt*.py` | Pre-LLM `validate_research_state` rejection (`0` calls on drift); linked-excerpt cross prompts; `<=2` full cross rounds; single `_ClaimsEnvelope` Stage 3 replay compatibility. |
| INV-S2-4 / INV-S2-5 / INV-S2-6 | `test/offline/test_stage2_manager_acceptance.py`, `test/offline/test_research_enabled.py` | Normal and programmatic Hold handoffs into real `Stage3Guard` + Trader; standalone CR duplicate heading rejection; `<=2` Manager calls; real SDK `APIConnectionError`/`InternalServerError` propagation (`free_text_calls == 0`); inert disabled mode. |

```bash
ruff check --no-cache .
GUARDRAILS_PERSIST=false python -B -m pytest -q -p no:cacheprovider test/offline/test_research_*.py test/offline/test_stage2_*.py
GUARDRAILS_PERSIST=false python -B -m pytest -q -p no:cacheprovider test/offline
```
