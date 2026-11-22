# Runtime Policy Catalog — Analyst Layer (Stage 1)

> When a degraded or failure path triggers, the system follows this catalog. Policies are deterministic and do not depend on LLM judgement.
> Requirement IDs use the official Appendix M prefixes (REQ-FR / REQ-INV / REQ-COST / REQ-GOV, ARCH-EA).
> Other stages append their own entries; cross-stage policies are noted per row.

| # | Trigger | System action | Observable result | Related requirements |
|---|---|---|---|---|
| P-AN-1 | A data source returns a sentinel (`NO_DATA_AVAILABLE:` / `DATA_UNAVAILABLE:`), a sentiment placeholder (`<stocktwits unavailable:` / `<Reddit unavailable:`), or an empty result | The analyst continues and produces a report; the ledger records the outcome; status is computed from failed dimensions (partial/missing); D-1/D-2/D-3 findings are generated | `provenance[].outcome`, `coverage`, `status`, `findings`; the quality summary block is shown downstream | REQ-FR-001 / REQ-FR-002 / REQ-FR-003 |
| P-AN-2 | The report cites data that was never fetched (uncalled indicator, price inconsistent with the snapshot, fabricated headline) | Emit D-4 with severity=error; do not modify the report | `findings` contains `id=D-4, severity=error`; downstream treats the report as unusable evidence | REQ-FR-004 |
| P-AN-3 | An analyst node raises a runtime exception (configuration/auth/security/invalid input/unknown) | **Do not absorb** (fail-closed): the exception propagates unchanged; no degraded report and no finding | The run fails; the CLI failure exit records `failed` with the error category (Stage 5 owns the audit) | REQ-INV-003 |
| P-AN-4 | The LLM provider does not respond / a single call times out | **Stage 5's `llm_timeout_seconds`** (default 180s per call, configurable) triggers an SDK timeout; the SDK error propagates unchanged | CLI records `failed` with reason `timeout`; note SDK retries multiply the wait (~180s x (1 + `llm_max_retries`)) | REQ-INV-003 (coordinated with Stage 5) |
| P-AN-5 | Guardrails itself raises (checker bug, data parsing failure) | **Fail-open**: catch it, emit an `info` finding ("checker crashed"), and continue; never block the analyst | An info-level crash record appears in `findings`; reports and downstream behaviour are unaffected | REQ-INV-004 |
| P-AN-6 | Downstream reads a missing/empty `analyst_quality` or missing fields | Treat it as `unknown`, never as healthy; `render` returns an empty string; downstream applies its own unknown policy (e.g., require cross-support) | No summary block; the unknown state is recorded in downstream docs | REQ-INV-004 / REQ-INV-007 |
| P-AN-7 | Four analysts write `analyst_quality` in parallel | The state merge reducer combines by analyst key; the subgraph export whitelist permits the key | Parent state contains all four keys; no lost writes or conflicts | REQ-INV-006 |
| P-AN-8 | Messages sent to the LLM exceed the compaction threshold | Keep the latest tool result in full; replace older results above `GUARDRAILS_COMPACT_THRESHOLD_CHARS` with a head/tail digest; state/checkpoint stay untouched | Fewer sent characters; full history remains in state; `GUARDRAILS_COMPACT=false` disables it | REQ-COST-001 |
| P-AN-9 | A quality persistence write fails | Best-effort: swallow the write error (no raise) and continue | The quality file is missing; audit may notice if the optional wiring is enabled; the run's terminal state is unaffected | REQ-FR-008 |

## Boundary with Stage 5

- P-AN-3/P-AN-4 hand failures to the CLI failure exit; Stage 5 owns the `failed` audit record and the single-request timeout implementation.
- This layer **does not** report analyst data-plane degradation to the global audit (first-version agreement: the audit does not cover that scope; a run that produces a final result is recorded as `success`). `analyst_quality` status/findings remain in state and in the quality files for future extensions.
- The global error-category vocabulary follows Stage 5's `ErrorCategory`; this layer does not import that module and only uses matching category names in docs and local constants.

## Stage 5 — Baseline, Run Audit and Reliability Runtime Policies

These policies describe deterministic code. Error names come from shared ErrorCategory. Technical fallback means an actual Structured-to-Free-text or configured Vendor switch, never investment Hold, REVIEW or another business decision.

| Policy | Trigger | System action | Observable result | Related requirements |
|---|---|---|---|---|
| P-S5-1 | Valid Structured object | Use the result through the existing output contract; no free-text | Zero fallback; business rating remains owned by its Agent | REQ-FR-031, REQ-INV-026 |
| P-S5-2 | Explicitly unsupported Structured | record_fallback(STRUCTURED_UNSUPPORTED) at the actual boundary, then one free-text call | One call and one record with a recording Scope; unchanged return contract | REQ-FR-031, REQ-INV-026 |
| P-S5-3 | None or definite Schema/parse failure | Record SCHEMA_PARSE at the actual switch, then call free-text once; propagate free-text failures | One actual-switch record; no fabricated rating | REQ-FR-031, REQ-INV-022, REQ-INV-026 |
| P-S5-4 | Timeout, rate limit, authentication, network, Provider-runtime or unknown exception | Propagate the original exception; no free-text or technical switch | Both counts zero; failed CLI outcome | REQ-FR-028, REQ-FR-029, REQ-INV-022 |
| P-S5-5 | Unset/invalid llm_timeout_seconds | Default 180 seconds if unset; reject invalid/non-positive values; forward to supported clients | Inspectable request-timeout configuration, not a Graph Deadline | REQ-FR-029 |
| P-S5-6 | Retryable idempotent Router read | Obtain shared RecoveryBudget permission before an additional same-Vendor call; default allowance 0 | Granted extra calls do not exceed app_retry_max_attempts | REQ-FR-030 |
| P-S5-7 | Exhausted budget or authentication/invalid-input/security/unknown error | No further same-Vendor application request; follow existing bounded error/Vendor policy | Zero additional calls for prohibited classes; no overrun | REQ-FR-028, REQ-FR-030 |
| P-S5-8 | Current Vendor unavailable and a permitted configured successor exists | Follow configured order; record only an actual switch | from_target, to_target and category; no record without a switch | REQ-FR-032, REQ-INV-026 |
| P-S5-9 | Configured Vendors exhausted or no data | Preserve existing unavailable/no-data semantics; distinguish NO_DATA and PROVIDER_UNAVAILABLE | No invented prices or unconfigured Vendor calls | REQ-FR-028, REQ-FR-032 |
| P-S5-10 | Valid final five-tier rating | Record success and actual rating | Same terminal facts in JSON/Markdown; success does not imply a direction hit | REQ-FR-025, REQ-FR-026 |
| P-S5-11 | Explicit REVIEW | Record review_required | No default BUY/SELL/Hold; REVIEW is unscored | REQ-FR-025, REQ-INV-022 |
| P-S5-12 | Escaping runtime exception or no valid final decision | Record failed and a safe category; retain the case | No fabricated successful rating; preserve interface exception semantics | REQ-FR-025, REQ-FR-028, REQ-INV-022 |
| P-S5-13 | Caught external interruption such as KeyboardInterrupt | Record interrupted; release the run Scope | Existing audit reflects interruption; no automatic-resume claim | REQ-FR-025, REQ-INV-023 |
| P-S5-14 | Audit begin/finish or fallback recording fails | Isolate observer errors; preserve return, exception and outcome | Incomplete audit_status or safe incompleteness notice when observable; no sensitive raw exception | REQ-FR-026, REQ-FR-027, REQ-INV-023 |
| P-S5-15 | Normal Audit persistence | Same-directory temporary JSON and atomic replacement; render Markdown from the final object | Readable terminal JSON; consistent Markdown facts | REQ-FR-027 |
| P-S5-16 | Aggregation/comparison | Read only Manifest, Audit and Decision Log; exact case_id pairing; no external execution/rerun | Retain success/failure cases; identical input gives consistent results | REQ-FR-022–REQ-FR-024, REQ-INV-025 |
| P-S5-17 | Pending, unobservable usage/SDK attempts, or Hold | Preserve unavailable values; score only settled directional ratings; allow settled Hold in Mean Alpha | No missing/Pending zero-fill; no Hold in directional hit denominator | REQ-FR-024, REQ-INV-025 |

### Boundaries with Stages 1–4

- S1 guardrails retain analyst partial/missing semantics. Run-level audit does not automatically convert them to technical fallback.
- S2 programmatic Hold is a business policy outcome, not technical fallback.
- S3 uses public Structured exception semantics without an unapproved extra recovery policy.
- S4 owns local PM free-text wiring and records at the actual switch. Its business approval/human-review outcomes remain S4-owned.

Recorder-count assertions require an active recording Scope; missing Scope and recorder faults must preserve the business result. Forced termination can leave running JSON and is distinct from caught interruption.

## Stage 2 — Bull/Bear Research and Research Manager Runtime Policies

| # | Trigger | System action | Observable result | Related requirements |
|---|---|---|---|---|
| P-S2-1 | Stage 1 report has `status=missing`, empty body, readable `finding.severity == "error"`, or explicit envelope identity mismatch | Classify report as `excluded` (even if malformed findings precede the error); omit from directional evidence; preserve original report and `analyst_quality` bytes | Report excluded in `research_state` quality evaluation; summary limits injected via `render_quality_summary(state)` | REQ-INV-027 / REQ-SEC-002 |
| P-S2-2 | Stage 1 quality envelope is absent/malformed (without readable error) or has `status=partial` | Classify as `unverified` or `supporting` only; inject limitations into prompts; prohibit directional Manager plans backed solely by `supporting` sources | Prompt limitation block + Manager `_check_directional_source` rejection | REQ-INV-027 / REQ-FR-037 |
| P-S2-3 | Reused `research_state` fails schema, ticker, trade_date, `snapshot_id`, evidence copy, or quality eligibility check | Abort immediately in Bull/Bear reuse path by raising `ValueError` prior to any LLM invocation | `ValueError` raised with `llm_calls == 0` | REQ-INV-029 |
| P-S2-4 | Report contains future-dated passages or claim fails evidence ID, fact check, per-turn cap (`>3` / `>600` chars), or conservative deduplication | Mask future spans in original coordinates before excerpt selection; reject invalid/over-budget claims or log duplicates with `duplicate_of`; never re-ask model | Entries in `claim_records.rejected` / `duplicates`; excluded from accepted debate and Manager evidence | REQ-INV-028 / REQ-FR-034 / REQ-FR-035 |
| P-S2-5 | Researcher or Manager hits explicit `structured unsupported` or schema parse technical incompatibility | Switch once to text path (`_ClaimsEnvelope` or text plan) and call Stage 5 `record_fallback`; Manager total call budget remains `<=2` | One Stage 5 technical fallback (`STRUCTURED_UNSUPPORTED` / `SCHEMA_PARSE`) recorded | REQ-INV-031 / P-S5-2 / P-S5-3 |
| P-S2-6 | Research Manager output fails content checks (sections, CR/LF duplicate heading, invalid ref, missing high-priority disposition, supporting-only directional call, or rating↔action mismatch) | Run at most 1 repair prompt on the same path; on 2nd content failure emit deterministic programmatic 3-section Hold without a 3rd call and without logging technical fallback | Public 3-section `investment_plan` (`could not be validated` Hold semantics) passed to Stage 3 (business outcome, not technical fallback) | REQ-INV-030 / REQ-FR-037 |
| P-S2-7 | Provider runtime exception occurs (`timeout`, auth, network, rate limit, provider 5xx, unknown) | **Fail-closed**: propagate original exception unchanged from Bull/Bear/Manager; zero repair, zero free-text fallback, zero Hold downgrade | Original SDK/runtime exception reaches Stage 5 CLI boundary (`run_audit.json` = `failed`); `free_text_calls == 0` | REQ-INV-031 / P-S5-4 |
