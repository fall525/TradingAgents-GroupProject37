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
