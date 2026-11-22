# Bug Diary

> One entry per significant defect: symptom, reproduction, classification, root cause, fix, and the invariant gap it exposed.

## BUG-2026-11-04-01 — Three Windows lock-simulation tests fail on macOS

- **Symptom**: `pytest test/offline` reports three failures on macOS:
  - `test_cache_writes.py::test_on_windows_the_lock_is_waited_for_while_another_writer_holds_it`
  - `test_cache_writes.py::test_on_windows_a_lock_that_cannot_be_taken_is_reported_not_retried_forever`
  - `test_cache_writes.py::test_on_windows_a_held_lock_is_reported_when_not_waiting`
- **Reproduction**: `conda activate tradingagents37 && python -m pytest test/offline/test_cache_writes.py -q`
- **Classification**: environment / test portability (not introduced by this change; present at baseline `cc8963d`)
- **Root cause**: the tests use `errno.EDEADLOCK`, which does not exist on macOS (defined only on Windows/Linux; measured `hasattr(errno, "EDEADLOCK") == False` on Python 3.13 macOS).
- **Fix**: this stage does not modify the test (outside the Stage 1 scope; Linux CI is unaffected); tracked as DEBT-001 for the test owner.
- **Invariant gap exposed**: none (this failure does not involve a Stage 1 invariant); recorded as a known baseline exemption in the verification constraints.

## Stage 5 — Historical Defect Records

Translated from the supplied D4 handoff. Reported dates, historical test counts and review verdicts are retained with attribution; they are separate from current documentation validation and later rerun evidence. Current source contains the corresponding safeguards. No historical log or experiment result is rewritten.

### BUG-2026-11-05-01 — Damaged HTTP JSON mistaken for Structured parse fallback

- **Symptom**: An HTTP 200 response with invalid JSON caused the OpenAI SDK to raise JSONDecodeError. Treating it as SCHEMA_PARSE could call free-text and mask a Provider-runtime failure.
- **Reproduction**: M1 tests use real OpenAI Adapters/SDK with httpx.MockTransport for `/v1/chat/completions` and `/v1/responses`. The original-exception assertion failed before repair.
- **Classification**: P0; classification/recovery eligibility.
- **Root cause**: Bare JSONDecodeError does not prove model-text parsing; it may be HTTP decoding. Blanket fallback eligibility was too broad.
- **Fix**: Reliability classifies bare JSONDecodeError as UNKNOWN, with no retry/fallback. Definite OutputParserException/Schema validation failures retain compatibility handling; no Provider rewrite.
- **Historical verification reported**: 109 related passes, 1326 full offline passes / 3 skips, Ruff passed. Damaged responses required HTTP requests=1, free-text=0, fallback=0 and original exception identity.
- **Invariant gap**: REQ-INV-022 (runtime failure cannot appear valid), REQ-INV-026 (no invented technical switch).
- **Status**: Reported fixed with the above offline evidence; current focused verification is recorded separately.

### BUG-2026-11-12-01 — Invalid Decision Log persisted before CLI failure classification

- **Symptom**: Blank decisions/invalid final_rating ended failed but had already created pending records and called successful cleanup. Invalid entries could block a later valid ticker/date run and Seed Preflight.
- **Reproduction**: `test/offline/test_cli_memory_log.py -k m4_a3_terminal` exercises fake Graph output with real CLI persistence: blank text, blank text with Buy and explicit UNKNOWN. Historical Red: 2 passed / 4 failed.
- **Classification**: P1; terminal consistency, persistence ordering, downstream contamination.
- **Root cause**: `_execute_analysis()` recorded decisions and invoked existing checkpoint cleanup before outer `run_analysis()` classified the outcome. This was an existing-call ordering defect, not a new checkpoint mechanism.
- **Fix**: Classify merged final State before successful writes. Only success/review_required follow existing persistence; failed outcomes write no new final State/Decision Log and do not trigger successful cleanup, while still finishing failed Audit.
- **Historical verification reported**: Green 6 passed; related regression 205 passed; M4-C full offline 1616 passed / 3 skipped; Ruff passed. Valid Buy and REVIEW retained their behavior.
- **Invariant gap**: REQ-INV-022 and REQ-INV-024 (preserve correct existing contracts/side effects).
- **Status**: Reported repaired/offline-verified. Historical polluted entries are outside this fix.

### BUG-2026-11-17-03 — PM-local actual free-text switch missing from Audit

- **Symptom**: PM called llm.invoke after invoke_structured returned None, but fallback count stayed zero; prior S5 tests allowed zero for this local branch.
- **Reproduction**: Unsupported Structured, None and definite Schema parse failures each caused one local free-text call without a matching recorder call.
- **Classification**: FR-003 cross-stage interface defect; missing technical-switch audit.
- **Root cause**: The PM-local branch bypassed the full shared Helper and did not record its own actual switch.
- **Fix**: Call shared record_fallback immediately before free-text, with STRUCTURED_UNSUPPORTED/SCHEMA_PARSE, and update the affected real-switch assertion.
- **Historical verification reported**: Codex code review passed. Acceptance scenarios require free-text=1/fallback=1 for allowed switches and both zero with propagation for timeout/runtime faults.
- **Invariant gap**: FR-003 completeness needed cross-stage coverage in addition to REQ-INV-026's no-duplicate/no-invented-record rule.
- **Status**: Handoff records fixed/reviewed on 2026-11-18. Current source/test verification is distinct from that dated report.

### BUG-2026-11-21-01 — Candidate Audit with a different configuration still aggregated

- **Symptom**: A Candidate case whose Audit recorded a configuration differing from the batch Manifest was still counted in the comparable metrics. A misconfigured run could therefore move Means and denominators that are presented as a controlled comparison.
- **Reproduction**: `test/offline/test_baseline.py -k config` covers a vendor override, a changed model or rounds value, a declared retry ceiling, a missing Audit configuration block and an incomplete Audit. Under the previous behaviour the differing case still entered the comparable aggregate.
- **Classification**: P1; Baseline correctness and comparability.
- **Root cause**: The aggregator compared no configuration at all. The Manifest declaration was treated as an input to the batch and every case that produced an Audit was assumed to share it.
- **Fix**: Each case now records `config_status`, `config_mismatches` and `config_unverifiable`, plus `comparable` with `not_comparable_reasons`. A wrong configuration isolates that case instead of rejecting the batch. Vendor tool-level overrides of a declared category count as conflicts; `app_retry_max_attempts` is checked only when the Manifest declares it, and incomplete Audits are still configuration-checked.
- **Historical verification reported**: Focused Baseline suite 56 passed; Ruff and `git diff --check` clean; full offline suite 2990 passed, 4 skipped, 108 subtests passed. Commit `06f644e`.
- **Invariant gap**: REQ-FR-022 (common configuration) and REQ-INV-025 (correct denominators and preserved facts).
- **Status**: Repaired and offline-verified on `dev/guoleilei`; local commit not pushed at the time of this record. The `_read_audit`/`_compare_config` semantics and the comparable-aggregate boundary are unchanged.

### BUG-2026-11-21-02 — Re-run settled from a stale Decision Log entry of an earlier run

- **Symptom**: A re-run of an already-logged case produced a new Audit, but the Decision Log kept only the first entry for that ticker and date, because the log dedups on that key. Aggregation then settled the new Audit with an entry it did not write, so Alpha and the paired Alpha delta could come from a stale decision and a differing re-run result could be reported with the earlier run's outcome.
- **Reproduction**: `test/offline/test_baseline.py` runs an Audit for a case whose only log entry was written by an earlier run. Before the fix the case was settled from that entry; the regression asserts the case cannot obtain Alpha from a run it does not own.
- **Classification**: P1; Baseline settlement correctness and paired Alpha integrity.
- **Root cause**: Nothing connected an Audit to the Decision Log entry it should settle against. The aggregator looked up entries by `(ticker, trade_date)`, which is exactly the key the log dedups on, so a later run silently inherited the first run's record.
- **Fix**: The Audit now records a Decision Log reference with the body digest and recipe of the decision it actually produced. The aggregator resolves that reference against the declared log, so a run that wrote no entry carries no reference and cannot settle.
- **Historical verification reported**: Covered by the focused Baseline and CLI Memory Log suites at commit `6b45fa3`; the CLI Memory Log case confirms `decision_log_ref` is written by the CLI itself rather than by the test.
- **Invariant gap**: REQ-INV-025 (Pending/unknown facts are not filled or overwritten).
- **Status**: Repaired and offline-verified on `dev/guoleilei`; local commit not pushed at the time of this record. The log format, the dedup behaviour in `memory/log.py` and the dependency direction `cli/audit.py` to `tradingagents.baseline` are unchanged.

### BUG-2026-11-21-03 — Intermediate link compared the body only

- **Symptom**: The first version of the fix accepted any log entry whose body text matched the Audit's digest. A mismatching rating, an entry stored under a different case key, or one generic body shared by several cases could each supply the settlement, so the case borrowed Alpha from a record that was not its own.
- **Reproduction**: Three regressions in `test/offline/test_baseline.py`: a same-key entry whose rating disagrees with the run, an entry carrying identical text under another case key, and three cases sharing one generic body where the middle case's own entry is missing while both neighbours are settled. All three passed under a body-only link and fail after the correction. Reverting the link to body-only makes all three fail again, which confirms their discriminating power.
- **Classification**: P1; Baseline settlement correctness, found during review of the fix for BUG-2026-11-21-02.
- **Root cause**: The link was decided by body text alone. The digest proved only that some entry held the same text, which is not the same as proving it belongs to this case and this rating; the uniqueness and rating checks that came later in the settlement path were not sufficient, and in the generic-body case they did not fire at all.
- **Fix**: `_decision_link` now requires one observed entry to pass the case key, the rating and the body at once. A missing, unsupported or differently-addressed reference stays `unverifiable`; a non-matching body is `log_mismatch`. Both keep the case, its real terminal outcome and the duration and usage, and leave Alpha and the paired Alpha delta empty. `content_match` still only asserts that the body matches, because identical text is deduped on a re-run.
- **Historical verification reported**: Focused Baseline and CLI Memory Log suites 70 passed at commit `6b45fa3`; Ruff and `git diff --check` clean; full offline suite 2990 passed, 4 skipped, 108 subtests passed.
- **Invariant gap**: REQ-INV-025 (Pending/unknown facts are not filled or overwritten) and REQ-FR-024 (settlement and Alpha denominators).
- **Status**: Corrected and offline-verified on `dev/guoleilei`; local commit not pushed at the time of this record. The `unverifiable`, `missing`, `ambiguous`, `rating_mismatch` and `matched` settlement states keep their previous precedence.

### BUG-2026-11-21-04 — Trailing newline in the decision lost a legitimate Alpha

- **Symptom**: A decision that ends with a newline, such as a `final_trade_decision` written with a trailing line break, produced `decision_link = log_mismatch` even though the log entry was correct, so a legitimate Alpha was dropped from the case and from the Mean Alpha denominator.
- **Reproduction**: `test/offline/test_baseline.py::test_digest_tolerates_trailing_newline_in_the_decision` writes a settled entry for a decision ending in `"\n"` and asserts `content_match`, a resolved settlement with Alpha 0.02 and a Mean Alpha of 0.02. It failed with `log_mismatch` before the fix.
- **Classification**: P1; Baseline settlement correctness, introduced by the digest added for BUG-2026-11-21-02.
- **Root cause**: The two sides of the digest disagreed about the body's identity. `decision_body()` digested the escaped text exactly as given, including trailing newlines, while the log reader already excluded them because the entry separator supplies its own line breaks. Identical stored decisions therefore hashed differently.
- **Fix**: Both sides now apply the same rule: `decision_body()` trims trailing newlines after escaping and the log reader yields `match.group(1).rstrip("\n")`. The separator's newlines are not part of the body. The test fixture computes its reference digest from the log's real storage convention, so it cannot hide the disagreement.
- **Historical verification reported**: The regression fails when the `.rstrip("\n")` is removed from `decision_body` and passes after restoring it; focused Baseline and CLI Memory Log suites 70 passed; full offline suite 2990 passed, 4 skipped, 108 subtests passed. Commit `6b45fa3`.
- **Invariant gap**: REQ-FR-024 (Mean Alpha denominator must not lose a verified settlement).
- **Status**: Repaired and offline-verified on `dev/guoleilei`; local commit not pushed at the time of this record. The digest recipe `sha256-utf8-v1`, the log format and the escaping behaviour are unchanged.

### BUG-2026-11-09-S2-01 — Malformed Stage 1 finding masked readable error finding (`dc45458`)

- **Symptom**: A Stage 1 quality envelope containing a readable `severity=error` finding was classified as `unverified` instead of `excluded` when preceded by a malformed finding entry, and report labels were duplicated by both helper and template.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_quality.py` with `findings=[<malformed>, {"id": "D-2", "severity": "error"}]`.
- **Classification**: Code Defect (order-dependent precedence bug)
- **Root cause**: `_finding_severities` / evaluator short-circuited on the first malformed finding instead of scanning all findings for readable errors, while helper and template both emitted report headers.
- **Fix**: Scan all findings with deterministic order-independent error precedence and emit labels strictly in the template (`dc45458`).
- **Invariant gap exposed**: `INV-S2-1` (`REQ-INV-027`) lacked mixed malformed + readable-error list ordering negative tests.

### BUG-2026-11-09-S2-02 — Embedded headings & standalone CR bypassed Manager validation (`f50eae1`, `d51690e`)

- **Symptom**: Research Manager output could embed extra `Recommendation:` / `Rationale:` / `Strategic Actions:` headings inside section bodies, and standalone carriage returns (`\r`) bypassed `re.MULTILINE` duplicate-heading detection.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_stage2_manager_acceptance.py` with `Rationale: ok\rRecommendation: Sell\nStrategic Actions: x`.
- **Classification**: Code Defect / Input Normalization Edge Case
- **Root cause**: Section validation did not reject extra embedded headings via the section matcher and did not normalize CRLF / standalone CR to LF before regex matching.
- **Fix**: Reuse the section matcher to treat embedded duplicate headings as content failure (`f50eae1`) and normalize `\r\n` / `\r` to `\n` before matching (`d51690e`).
- **Invariant gap exposed**: `INV-S2-4` (`REQ-INV-030`) lacked embedded-heading and control-character (`\r`) adversarial tests.

### BUG-2026-11-17-S2-03 — Future-date passage filter leaks & duplicate openings (`be59d34`, `4d90e76`)

- **Symptom**: Future-dated passages following past passages leaked into excerpts; leading future sentences caused valid subsequent past passages to be discarded; second date markers inside a sentence were overridden by the first date; and multi-round turns re-registered `openings`.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_state.py` on mixed past/future passages and multi-turn runs.
- **Classification**: Code Defect (coordinate & idempotency logic)
- **Root cause**: Passage slicing occurred after truncation rather than masking future spans in original report coordinates, and `openings` lacked per-analyst once-only guards.
- **Fix**: Slice passages and mask future spans in original report coordinates before selecting the first non-empty valid run (`be59d34`), and enforce once-per-analyst opening registration (`4d90e76`).
- **Invariant gap exposed**: `INV-S2-2` (`REQ-INV-028`) lacked dual-date sentence and mixed-order passage regression cases.

### BUG-2026-11-17-S2-04 — Fact-check false consistency on dates, units, negations & mixed claims (`09d27ba`, `cf26688`)

- **Symptom**: Historical `100` and future `999` in one span shared wrong date attribution; source `RSI 58%` matched unitless `RSI 58`; `RSI was not 58` passed as supporting `RSI 58`; mixed claims passed after verifying only one sub-clause; and dual-date claims were judged consistent.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_fact_check.py`.
- **Classification**: Code Defect (verifier precision gap)
- **Root cause**: Missing per-observation date attribution, strict unit matching, negation detection, residual fact-assertion scanning, and ambiguous dual-date rejection.
- **Fix**: Bind dates per observation, enforce unit/negation/residual checks (`09d27ba`), and classify ambiguous dual-date claims as `unverifiable` (`cf26688`).
- **Invariant gap exposed**: `REQ-FR-034` needed adversarial unit, negation, compound-claim, and dual-date negative tests.

### BUG-2026-11-18-S2-05 — Deduplication budget, target poisoning & normalization loss (`6d41418`, `96519db`, `987df65`)

- **Symptom**: Duplicate claims consumed new-claim budget; over-budget rejected claims became duplicate targets; duplicates remained in accepted debate arguments; normalization stripped `<`/`>`/`+/-`/units/`‰`; and parser citation counts failed to persist into `research_state`.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_claims_duplicates.py test/offline/test_research_claims_counts.py`.
- **Classification**: Code Defect (ordering & normalization)
- **Root cause**: Deduplication checked budget first, registered rejected entries in the duplicate index, and stripped quantitative operators/units during normalization.
- **Fix**: Check existing duplicates before budget consumption, register only accepted unique claims as duplicate targets (`6d41418`), exclude duplicates from debate (`96519db`), preserve comparison operators/units/permille, and wire citation counts through `extract_opening_claims` and `research_state` (`987df65`).
- **Invariant gap exposed**: `REQ-FR-035` lacked ordering tests across over-budget + duplicate sequences and directional operator preservation tests.

### BUG-2026-11-19-S2-06 — Reuse identity gap & legacy snapshot skipping cross rounds (`7c28f51`, `5dba5d2`)

- **Symptom**: Reused `research_state` skipped live symbol/date/evidence/quality checks on some paths, and legacy enhanced snapshots lacking `expected_actor` with legacy `max_debate_rounds=1` routed directly to Manager after openings without running any cross round.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_brief_reuse_validation.py test/offline/test_research_cross_rounds.py`.
- **Classification**: Code Defect (boundary & state migration)
- **Root cause**: Incomplete validation on Bull/Bear snapshot reuse and legacy `max_debate_rounds` interfering with enhanced routing.
- **Fix**: Enforce full `validate_research_state` checks before LLM invocation (`7c28f51`), derive `expected_actor` from committed turn counts below the cross cap, and restrict `max_debate_rounds` to `research_enabled=False` (`5dba5d2`).
- **Invariant gap exposed**: `INV-S2-3` (`REQ-INV-029`) and `REQ-FR-036` required legacy-snapshot migration tests under `research_enabled=True`.

### BUG-2026-11-19-S2-07 — Split cross-round schema broke 8 Stage 3 tests & prompt leakage (`625512a`, `ca46831`)

- **Symptom**: Full offline regression failed on 8 `test_stage3_full_pipeline.py` cases after introducing a separate cross-round Pydantic schema; initial cross prompts also dumped the entire `shared_brief`, marked unresolved items as accepted, and altered opening/disabled prompt ordering.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_stage3_full_pipeline.py test/offline/test_research_cross_prompt_regressions.py`.
- **Classification**: Hidden Dependency / Cross-Stage Regression
- **Root cause**: Stage 3 replay test doubles counted researcher structured calls by schema identity; cross prompt builder injected unlinked brief text and reordered disabled/opening prompts.
- **Fix**: Keep a single `_ClaimsEnvelope` with optional `responses` (`625512a`); inject only excerpts linked to displayed claims, separate accepted vs unresolved items, and restore opening/disabled prompt ordering (`ca46831`).
- **Invariant gap exposed**: Cross-stage schema identity preservation (`ARCH-EA-004`) was missing from `structural-constraints.md`.

### BUG-2026-11-20-S2-08 — Shared schemas.py pollution, hidden Manager targets & false-negative test (`5092355`, `9742d3f`, `f44ffe3`)

- **Symptom**: `EnhancedResearchPlan` / `ManagerDisposition` temporarily entered shared `agents/schemas.py`; Manager prompt omitted already-answered high-priority `unresolved` claims needed for mandatory dispositions; acceptance test passed a `list` instead of `records.append` to fallback recorder; and provider network/5xx coverage lacked real SDK error objects.
- **Reproduction**: `GUARDRAILS_PERSIST=false python -B -m pytest -q test/offline/test_research_manager_evidence.py test/offline/test_stage2_manager_acceptance.py`.
- **Classification**: Architecture Boundary Violation & Test Defect
- **Root cause**: Agent placed internal Stage 2 Manager models in shared `schemas.py`, filtered prompt disposition targets only by `pending` status, and mis-wired a test callback.
- **Fix**: Relocate `EnhancedResearchPlan` / `ManagerDisposition` into `research_support/manager_plan.py` and unify structured/text validation (`5092355`), render a dedicated `Required dispositions` block matching `manager_requirements.disposition_claim_ids` (`9742d3f`), fix the acceptance recorder callback, and add real provider SDK `APIConnectionError` & `InternalServerError` 500 runtime tests (`f44ffe3`).
- **Invariant gap exposed**: `ARCH-EA-004`, `INV-S2-4`, and `INV-S2-5` required cross-stage schema isolation and real SDK error verification.
