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
