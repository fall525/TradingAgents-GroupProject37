# Review Memo

> One memo per PR/commit batch. Covers spec alignment, architecture alignment, code and test quality, operational metadata, security and efficiency. Verdict: APPROVE / CHANGES REQUIRED / REJECT.

## Template

```
### RM-YYYY-MM-DD-NN — <batch title>
- Scope (files/requirement IDs):
- Spec alignment:
- Architecture alignment (ADR/constraints):
- Code & test quality:
- Operational metadata (logs/metrics/AI-use log):
- Security & efficiency:
- Verdict:
- Notes:
```

---

## RM-2026-11-04-01 — Stage 1 governance baseline and development entry point

- **Scope**: `AGENTS.md`, `Prompt.md`, `docs/req/*`, `docs/architecture/*` (ADR-001/002, invariants, runtime-policy-catalog, trace-matrix, memory-design, permission-model, evaluation-table/logbook), `docs/code-governance/*`, `.opencode/*`, `.agent/*`, `docs/ai-use-log.yaml`. No runtime code.
- **Spec alignment**: satisfies D1 (requirements registry + schema), D2 (ADR / invariant register / trace matrix / memory design / runtime policy catalog / permission model / candidate evaluation table), D3 (AGENTS / rules / permissions), D4 (verification constraints / review memo / debt register / bug diary); D9's launch workflow is in `Prompt.md`.
- **Architecture alignment**: ADR-002 records the `analyst_quality` wiring decision (additive state key + subgraph whitelist), with alternatives and reopen conditions; consistent with "extend the existing baseline".
- **Code & test quality**: no code in this batch; the environment baseline has `ruff` passing and `pytest test/offline` at 1259 passed (3 macOS-only pre-existing failures tracked in DEBT-001).
- **Operational metadata**: the AI-use log records the opencode planning session (AIU-2026-11-04-001).
- **Security & efficiency**: no credentials in the documents; no runtime impact.
- **Verdict**: APPROVE (documentation batch).
- **Notes**: Requirements were realigned to the official Appendix M format (REQ-FR/INV/COST/GOV, ARCH-EA; metric + threshold + verification; depends_on and explicit trade-off per entry). Each code feature will be reviewed separately.

---

## RM-2026-11-04-02 — REQ-FR-007 / REQ-INV-007 / REQ-INV-008 tests (red)

- **Scope**: `test/offline/test_guardrails_render_envelope.py` (14 new tests; tests only).
- **Spec alignment**: REQ-FR-007 (trigger iff any finding >= threshold or any status != ok; table `Analyst | Status | Flags`; five RULES; <=300-token proxy; threshold override) and REQ-INV-007/008 (missing/unknown never ok; row status and flag fidelity; no `report_md` leakage).
- **Architecture alignment**: Tests consume only `guardrails.render` and `guardrails.envelope`; no graph, agent, or dataflows import. No frozen path changed.
- **Code & test quality**: Fake envelopes; offline; no network. Three initial fidelity checks were too weak (substring matching); revised to parse table rows and assert Status/Flags cells per analyst. `ruff check .` passes; pytest is intentionally red (10 failed, 12 passed) because `render.py` is still the stub.
- **Operational metadata**: AI-use log entry AIU-2026-11-04-008 added; agent/model/session use the opencode session.
- **Security & efficiency**: No credentials; no runtime cost.
- **Verdict**: APPROVE (tests; implementation follows).
- **Notes**: This batch exercises the Test Approval Gate: tests are committed before implementation and must stay red until `render.py` is implemented.

---

## RM-2026-11-04-03 — REQ-FR-007 quality summary renderer

- **Scope**: `src/tradingagents/guardrails/render.py` (implementation; tests unchanged).
- **Spec alignment**: REQ-FR-007 (trigger iff any finding >= threshold or any status != ok; table `Analyst | Status | Flags`; five RULES; <=300-token proxy; threshold override), REQ-INV-004 (never raises), REQ-INV-007 (missing/unknown never ok), REQ-INV-008 (row status and flags reflect the envelope; no `report_md`).
- **Architecture alignment**: `guardrails` imports only `os`; no graph/agent/dataflows import; no frozen path changed.
- **Code & test quality**: Defensive envelope parsing; canonical analyst order; flags deduplicated and limited to `>= warn`; report body never embedded; exception guard returns `""`. `ruff check .` passes; render tests 22 passed; full offline suite 1289 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-04-009; trace matrix statuses for FR-001/006/007 and INV-004/007/008 updated to `verified`.
- **Security & efficiency**: No credentials; block is ~100 whitespace tokens in the sample, below the 300-token budget.
- **Verdict**: APPROVE.
- **Notes**: Direct-quality-mapping compatibility from design §3.1 is not implemented yet; it will be covered by the next small test-first step.

---

## RM-2026-11-04-04 — Render accepts direct quality mappings

- **Scope**: `src/tradingagents/guardrails/render.py` (interface extension; tests unchanged after the approved test commit).
- **Spec alignment**: Design §3.1 (`render_quality_summary` accepts state or a direct quality mapping); no requirement behaviour changed.
- **Architecture alignment**: Standard-library `collections.abc.Mapping` only; no cross-layer import.
- **Code & test quality**: `state["analyst_quality"]` still takes precedence; direct `{analyst: envelope}` is the fallback; defensive parsing and `never raises` preserved. `ruff` passes; 23 render tests pass; full offline 1290 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-04-011.
- **Security & efficiency**: No credentials; no change to block size.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-01 — REQ-FR-002 / REQ-FR-003 degradation tests (red)

- **Scope**: `test/offline/test_guardrails_degradation.py` (9 tests; tests only).
- **Spec alignment**: REQ-FR-002 (failed dimension + no EN/CN declaration -> D-2 error; `confidence=low` alone is not a declaration) and REQ-FR-003 (directional term in the same blank-line paragraph as the failed dimension -> D-3 warn).
- **Architecture alignment**: Tests call the planned `guardrails.checks.run_checks(analyst, report, ledger, evidence=None)` interface; no graph/agent/dataflows import; no frozen path changed.
- **Code & test quality**: Fixed 3-sample positive/negative/clean coverage per requirement plus Chinese and sentiment cases; offline; no network. `ruff` passes; pytest is intentionally red because the `checks` package does not exist yet.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-001.
- **Security & efficiency**: No credentials; no runtime impact.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-02 — D-2/D-3 degradation checks

- **Scope**: `src/tradingagents/guardrails/checks/__init__.py`, `checks/degradation.py`.
- **Spec alignment**: REQ-FR-002 (failed dimension without EN/CN declaration -> D-2 error) and REQ-FR-003 (directional term in the same blank-line paragraph as the failed dimension -> D-3 warn).
- **Architecture alignment**: `run_checks` is the single registry entry point; checks import only `guardrails.envelope` and the standard library; no graph/agent/dataflows import.
- **Code & test quality**: Per-tool dimension keyword map (news/price/technical/fundamental/social); failed outcome = `outcome != "ok"`; declaration patterns and directional terms match the requirement; `confidence=low` does not suppress D-2. `ruff` passes; 9 degradation tests pass; full offline 1299 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-002; trace matrix FR-002/003 moved to `verified`.
- **Security & efficiency**: No credentials; deterministic string checks only.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-03 — REQ-FR-004 D-4 tests (red)

- **Scope**: `test/offline/test_guardrails_degradation.py` (7 new tests; tests only).
- **Spec alignment**: REQ-FR-004 — uncalled whitelist indicator, price outside 1%, fabricated headline below difflib 0.8, and clean/matching negative cases.
- **Architecture alignment**: Tests use the planned `run_checks(analyst, report, ledger, evidence)` interface with a plain `{snapshot, news}` evidence mapping; no cross-layer import.
- **Code & test quality**: Fault-injection positives plus clean negatives; offline; no network. `ruff` passes; the three fault tests are intentionally red (3 failed, 13 passed) because D-4 is not implemented.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-003.
- **Security & efficiency**: No credentials; no runtime cost.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-04 — D-4 unsourced-data detection

- **Scope**: `src/tradingagents/guardrails/checks/degradation.py`, `checks/__init__.py`.
- **Spec alignment**: REQ-FR-004 — whitelisted indicators must appear in `get_indicators` args; price claims must match a verified snapshot number within 1%; quoted headlines must reach difflib similarity 0.8 against `get_news` output.
- **Architecture alignment**: Deterministic checks only; no network; standard library `difflib`/`re`; no graph/agent/dataflows import.
- **Code & test quality**: 7 new tests cover the four required samples plus clean/negative cases; evidence is a plain `{snapshot, news}` mapping for offline testing. `ruff` passes; 16 degradation tests pass; full offline 1306 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-003; trace matrix FR-004 marked verified for the check, with snapshot/evidence wiring still pending.
- **Security & efficiency**: No credentials; bounded regex/similarity work.
- **Verdict**: APPROVE.
- **Notes**: Duplicate price findings are possible when both the context regex and the currency-symbol regex match the same number; this is a presentation-level refinement for the evidence integration step.

---

## RM-2026-11-05-05 — REQ-FR-005 ID-3 currency tests (red)

- **Scope**: `test/offline/test_guardrails_currency.py` (7 test functions, including a 10-case suffix parametrization; tests only).
- **Spec alignment**: REQ-FR-005 — suffix map, profile refinement, explicit currency conflict -> ID-3 warn, bare `$` exempt for non-USD.
- **Architecture alignment**: Tests target the planned `guardrails.evidence.resolve_expected_currency` and `guardrails.checks.currency.check_currency` interfaces; no cross-layer import.
- **Code & test quality**: Positive/negative coverage for HKD, JPY, USD, CNY, GBp and profile override; offline. `ruff` passes; pytest is intentionally red because the currency modules do not exist yet.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-005.
- **Security & efficiency**: No credentials; deterministic currency parsing only.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-06 — ID-3 currency implementation

- **Scope**: `src/tradingagents/guardrails/evidence.py`, `checks/currency.py`.
- **Spec alignment**: REQ-FR-005 — suffix map, profile override, explicit symbol/code conflict -> ID-3 warn, bare `$` exempt for non-USD, `¥` accepted for JPY/CNY, `£` accepted for GBp/GBP, `HK$` -> HKD.
- **Architecture alignment**: `evidence.py` is a pure resolver; `checks/currency.py` imports only `envelope` and `evidence`; no cross-layer import.
- **Code & test quality**: Token-boundary code matching; ambiguous-symbol resolution; deterministic. `ruff` passes; 17 currency tests pass; full offline 1323 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-006; trace matrix FR-005 marked verified for the check, runtime wiring pending.
- **Security & efficiency**: No credentials; bounded parsing.
- **Verdict**: APPROVE.
- **Notes**: Ambiguous `¥` on a conflicting instrument can produce one finding per possible currency; a presentation-level dedupe can follow with the runtime wiring.

---

## RM-2026-11-05-07 — analyst_quality wiring tests (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (4 tests; tests only).
- **Spec alignment**: REQ-INV-006 (merge reducer, None-safe, two writers keep both keys) and ARCH-EA-001 (subgraph output whitelist includes `analyst_quality`).
- **Architecture alignment**: Tests exercise only the two approved additive edits (`agents/state.py`, `graph/setup.py`); no other graph/agent behaviour changed.
- **Code & test quality**: Direct reducer test plus a small StateGraph and a compiled `_analyst_graph` with a fake agent; offline. `ruff` passes; pytest is intentionally red because the reducer/field do not exist yet.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-007.
- **Security & efficiency**: No credentials; no runtime cost.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-08 — analyst_quality wiring implementation

- **Scope**: `src/tradingagents/agents/state.py`, `src/tradingagents/graph/setup.py` (the two approved additive edits only).
- **Spec alignment**: REQ-INV-006 (None-safe merge reducer; both analyst keys survive) and ARCH-EA-001 (wiring limited to two files).
- **Architecture alignment**: No existing state key, report key, signature, or graph topology changed; the subgraph output whitelist gains only `analyst_quality`.
- **Code & test quality**: Reducer is `{**(left or {}), **(right or {})}`; integration tests cover reducer metadata, None handling, a two-writer StateGraph, and the compiled subgraph output. `ruff` passes; 7 integration tests pass; full offline 1330 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-008; trace matrix INV-006 and ARCH-EA-001 marked verified.
- **Security & efficiency**: No credentials; no behaviour change beyond the new channel.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-09 — guard_analyst wrapper tests (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (8 wrapper tests; tests only).
- **Spec alignment**: REQ-INV-001 (byte-identical report), REQ-FR-006 (envelope), REQ-FR-001/009 (ledger provenance), REQ-FR-002 (D-2), REQ-FR-005 (ID-3), REQ-FR-008 (persistence), REQ-INV-003 (fail-closed propagation), bare-state fail-open.
- **Architecture alignment**: Tests target `guardrails.wrap.guard_analyst` and the existing envelope/checks; no frozen path changed.
- **Code & test quality**: Fake nodes and messages; `tmp_path` + `monkeypatch`; offline. `ruff` passes; pytest is intentionally red because the wrapper module does not exist yet.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-009.
- **Security & efficiency**: No credentials; no network.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-10 — ledger-from-state regression test (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (one regression test).
- **Spec alignment**: REQ-FR-001/009 — provenance must cover tool calls whose results live in state, not only messages returned by the current node call.
- **Architecture alignment**: Reproduces the real analyst-node shape (state carries the tool round; result carries a new AIMessage).
- **Code & test quality**: Minimal focused test; `ruff` passes; red because the wrapper's current ledger source is result-first with a fallback only when the key is absent.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-010.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE (regression test; fix follows).

---

## RM-2026-11-05-11 — guard_analyst implementation

- **Scope**: `src/tradingagents/guardrails/config.py`, `ledger.py`, `wrap.py`.
- **Spec alignment**: REQ-FR-001/006/008/009, REQ-INV-001/003 — terminal grading, envelope, provenance, findings, persistence, disabled passthrough, fail-closed propagation.
- **Architecture alignment**: Guardrails imports only the standard library, `guardrails.*`, and `dataflows.symbols.safe_ticker_component`; no graph/agent/state import. `tools` is accepted but unused, preserving the planned signature.
- **Code & test quality**: Ledger merges state+result histories with message-identity dedupe and pairs tool calls by `tool_call_id`; status is unknown/ok/partial/missing; persistence uses the sanitized ticker path and is best-effort. `ruff` passes; 16 integration tests pass; full offline 1339 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-011; trace matrix FR-009/INV-001 verified, FR-008/INV-003 implemented.
- **Security & efficiency**: Path traversal is mitigated with `safe_ticker_component`; checker exceptions currently propagate (runtime policy P-AN-5 fail-open is a follow-up).
- **Verdict**: APPROVE.
- **Notes**: Persistence currently requires `GUARDRAILS_PERSIST_DIR`; the `results_dir` fallback/default is the next test-first step. Dedicated `test_guardrails_fail_closed.py`/`test_guardrails_disabled.py` are still pending.

---

## RM-2026-11-05-12 — results_dir persistence fallback test (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (autouse isolation fixture + one red test).
- **Spec alignment**: REQ-FR-008 — when `GUARDRAILS_PERSIST_DIR` is unset, write under `TRADINGAGENTS_RESULTS_DIR`.
- **Architecture alignment**: Test-only; no production path changed.
- **Code & test quality**: Autouse fixture prevents accidental writes to the real home results dir; the new test is focused and red for the missing fallback.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-012.
- **Security & efficiency**: No credentials; test isolation improved.
- **Verdict**: APPROVE (test; config fallback follows).

---

## RM-2026-11-05-13 — results_dir persistence fallback implementation

- **Scope**: `src/tradingagents/guardrails/config.py`.
- **Spec alignment**: REQ-FR-008 default persistence — `GUARDRAILS_PERSIST_DIR` -> `TRADINGAGENTS_RESULTS_DIR` -> `~/.tradingagents/logs`.
- **Architecture alignment**: Environment-only configuration; no `default_config.py` change.
- **Code & test quality**: `persist_dir()` always returns a non-empty path; the explicit-dir and results-dir tests both pass. `ruff` passes; 17 integration tests pass; full offline 1340 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-013; trace matrix FR-008 marked verified.
- **Security & efficiency**: Path is sanitized by `safe_ticker_component` at the writer; no credentials.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-14 — analyst factory wrapping tests (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (parametrized factory test + FakeLLM).
- **Spec alignment**: REQ-FR-006/INV-001 — factory nodes keep the report and emit `analyst_quality`.
- **Architecture alignment**: Uses the real `create_market_analyst`/`create_news_analyst`/`create_fundamentals_analyst` factories with a fake LLM; no network.
- **Code & test quality**: FakeLLM is a `RunnableLambda` subclass with `bind_tools`; three parametrizations; `ruff` passes; red because factories do not wrap yet.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-014.
- **Security & efficiency**: No credentials; no network.
- **Verdict**: APPROVE (tests; factory wrapping follows).

---

## RM-2026-11-05-15 — analyst factory wrapping

- **Scope**: four `src/tradingagents/agents/analysts/*_analyst.py` files (factory return only).
- **Spec alignment**: REQ-FR-006/INV-001 — the runtime analyst nodes now emit `analyst_quality` while keeping report bytes and exports unchanged.
- **Architecture alignment**: `agents/analysts -> guardrails.wrap` one-way import; `TOOLS`, `WRAP_UP`, `create_*_analyst(llm)` and `take_turn` signatures unchanged.
- **Code & test quality**: Existing analyst/graph tests remain green; factory integration tests pass; full offline 1343 passed with the 3 known macOS-only failures (DEBT-001). `ruff` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-015.
- **Security & efficiency**: No credentials; no graph topology change.
- **Verdict**: APPROVE.
- **Notes**: Sentiment still has no prefetch ledger entries; `record_prefetch` is the next step.

---

## RM-2026-11-05-16 — sentiment prefetch ledger test (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (one sentiment prefetch test).
- **Spec alignment**: REQ-FR-001/002/009 — sentiment source prefetches must reach the ledger so D-2/status work for the sentiment analyst.
- **Architecture alignment**: Test uses the real sentiment factory with monkeypatched fetchers and a MagicMock LLM; no network.
- **Code & test quality**: Asserts provenance tools, placeholder classification, partial status, and D-2; `ruff` passes; red because prefetch is not recorded.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-016.
- **Security & efficiency**: No credentials; no network.
- **Verdict**: APPROVE (test; prefetch implementation follows).

---

## RM-2026-11-05-17 — sentiment prefetch ledger implementation

- **Scope**: `guardrails/ledger.py`, `wrap.py`, `__init__.py`, `agents/analysts/sentiment_analyst.py`.
- **Spec alignment**: REQ-FR-001/002/009 — sentiment's pre-fetched news/StockTwits/Reddit sources now reach the ledger, so classification, status and D-2 apply to sentiment.
- **Architecture alignment**: One-way `sentiment -> guardrails.ledger` import; thread-local staging avoids cross-analyst contamination.
- **Code & test quality**: Records carry tool/args/outcome/detail/vendor_chain; the wrapper drains them before checks; `reset()` is exported for tests. `ruff` passes; 21 integration tests pass; full offline 1344 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-017.
- **Security & efficiency**: No credentials; no network.
- **Verdict**: APPROVE.
- **Notes**: Stale prefetch could remain if the sentiment node raises before the wrapper drains; a cleanup guard is a follow-up.

---

## RM-2026-11-05-18 — disabled and fail-closed tests

- **Scope**: `test/offline/test_guardrails_disabled.py`, `test_guardrails_fail_closed.py` (4 tests).
- **Spec alignment**: REQ-FR-010 (inert disabled mode) and REQ-INV-003 (exception propagation, no envelope/file).
- **Architecture alignment**: Tests use only the public wrapper/render functions; tmp_path isolation.
- **Code & test quality**: Covers wrapper passthrough, no-file, render empty, and exception identity. `ruff` passes; one test is intentionally red because render does not yet honor `GUARDRAILS_ENABLED`.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-018.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE (tests; render guard follows).

---

## RM-2026-11-05-19 — render disabled-mode guard

- **Scope**: `src/tradingagents/guardrails/render.py`.
- **Spec alignment**: REQ-FR-010 — render returns `""` when the layer is disabled, even if quality data is present.
- **Architecture alignment**: `render -> config` only; no cross-layer import.
- **Code & test quality**: Guard is inside the existing `try`, so REQ-INV-004 still holds. `ruff` passes; 27 targeted tests pass; full offline 1348 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-05-019; trace matrix FR-010 and INV-003 marked verified.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-20 — compaction tests (red)

- **Scope**: `test/offline/test_guardrails_compaction.py` (5 tests).
- **Spec alignment**: REQ-COST-001 — >=50% sent-character reduction on 15x3000-char fixture, latest full, older digest, originals unchanged, disabled no-op.
- **Architecture alignment**: Targets the planned `guardrails.context.compact_for_send`; no production code yet.
- **Code & test quality**: Deterministic fixture; `ruff` passes; pytest is intentionally red because `context.py` does not exist.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-020.
- **Security & efficiency**: No credentials; no network.
- **Verdict**: APPROVE (tests; implementation follows).

---

## RM-2026-11-05-21 — WRAP_UP compaction regression test (red)

- **Scope**: `test/offline/test_guardrails_compaction.py` (one regression test).
- **Spec alignment**: REQ-COST-001 — the WRAP_UP final-report turn is also an LLM send and must use compacted history.
- **Architecture alignment**: Test drives the real `take_turn` with a capturing Runnable; no production change.
- **Code & test quality**: Captures the formatted prompt, asserts a digest marker and the latest full result; `ruff` passes; red because `turn.py` compacts only the non-WRAP_UP path.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-021.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE (regression test; fix follows).

---

## RM-2026-11-05-22 — send-time compaction implementation

- **Scope**: `src/tradingagents/guardrails/context.py`, `agents/analysts/turn.py`.
- **Spec alignment**: REQ-COST-001 — latest tool result full, older over-threshold results digested, >=50% sent-character reduction, originals unchanged, disabled no-op, both normal and WRAP_UP sends.
- **Architecture alignment**: `turn -> guardrails.context` one-way; `take_turn` signature unchanged; compacts only the send path.
- **Code & test quality**: `model_copy` preserves message types; digest keeps 400 head/tail and the omitted count; 6 compaction tests pass; full offline 1354 passed with the 3 known macOS-only failures (DEBT-001). `ruff` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-022; trace matrix COST-001 marked verified.
- **Security & efficiency**: No credentials; reduced tokens/cost.
- **Verdict**: APPROVE.

---

## RM-2026-11-05-23 — CI lint fix (import ordering)

- **Scope**: `test/offline/test_guardrails_currency.py` (one blank line).
- **Spec alignment**: D7 static-analysis gate; no requirement behaviour changed.
- **Architecture alignment**: Test-only; no production path.
- **Code & test quality**: The local cached `ruff check .` masked the I001 that CI's fresh install caught; `ruff check --no-cache .` now passes and the 17 currency tests pass.
- **Operational metadata**: AI-use log entry AIU-2026-11-05-023.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE.
- **Notes**: Use `ruff check --no-cache .` locally before commit to match CI.

---

## RM-2026-11-06-01 — INV-005/INV-006 integration tests

- **Scope**: `test/offline/test_guardrails_integration.py` (3 invariant tests).
- **Spec alignment**: REQ-INV-005 (canonical keys, read-only render) and REQ-INV-006 (four writers keep all keys).
- **Architecture alignment**: Uses the real `StateGraph(AgentState)` and wrapper; no production change.
- **Code & test quality**: Social maps to sentiment; keys constrained to the allowed set; four-node reducer check; render mutation check. `ruff --no-cache` passes; 24 integration tests pass.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-001; trace matrix INV-005 marked verified.
- **Security & efficiency**: No credentials; no runtime cost.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-02 — checker crash fail-open test (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (one test).
- **Spec alignment**: Runtime policy P-AN-5 — a checker crash must not fail the analyst; report/envelope preserved and an info finding recorded.
- **Architecture alignment**: Monkeypatches the wrapper's `run_checks`; no production change.
- **Code & test quality**: Asserts report preservation, envelope presence, CHECK-ERROR info finding; `ruff --no-cache` passes; red because the wrapper does not catch checker exceptions.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-002.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE (test; implementation follows).

---

## RM-2026-11-06-03 — checker crash fail-open implementation

- **Scope**: `src/tradingagents/guardrails/policy.py`, `wrap.py`.
- **Spec alignment**: Runtime policy P-AN-5 — checker crashes are fail-open with an info finding; analyst node exceptions remain fail-closed.
- **Architecture alignment**: `wrap -> policy`; policy imports only the envelope model; no cross-layer import.
- **Code & test quality**: A single CHECK-ERROR info finding replaces crashed-check findings; the envelope is still built and persisted; report bytes unchanged. `ruff --no-cache` passes; 25 integration tests pass; full offline 1355 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-06-003; trace matrix INV-002 and ARCH-EA-002 marked verified.
- **Security & efficiency**: No credentials; no behaviour change for healthy checkers.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-04 — full-graph guardrails end-to-end test

- **Scope**: `test/offline/test_guardrails_end_to_end.py` (one test).
- **Spec alignment**: REQ-FR-006/FR-008 and REQ-INV-006 — a full offline run yields four envelopes, byte-identical reports, and four persisted quality files.
- **Architecture alignment**: Reuses the existing scripted model and offline vendor fixture; no production change.
- **Code & test quality**: Asserts the four canonical keys, report byte equality, and exactly four JSON files; `ruff --no-cache` passes; full offline 1359 passed with the 3 known macOS-only failures (DEBT-001).
- **Operational metadata**: AI-use log entry AIU-2026-11-06-004.
- **Security & efficiency**: No credentials; offline only.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-05 — D7 CI blocking gates

- **Scope**: `scripts/*.py`, `.github/workflows/ci.yml`.
- **Spec alignment**: D7 gates 1–6 — test approval, static analysis/contract/permissions, requirements schema, semantic evaluation, regression, AI-use log.
- **Architecture alignment**: Gate scripts are supervisor tooling; they enforce the existing requirements and permission model rather than adding runtime behaviour.
- **Code & test quality**: `check_test_approval` walks the commit range in order; `validate_requirements` checks schema, duplicate IDs and dangling dependencies; `check_exports` pins the analyst export surface; `check_ai_use_log` verifies the fixed opencode identity and log-update rule; `check_semantic_gate` blocks prompt changes without an evaluation-log change; `check_permissions` checks default-deny and the frozen-path/ADR rule. Local run: all gates PASS; requirements registry valid; log entries valid.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-005.
- **Security & efficiency**: No credentials; `pip check` and `compileall` added to static analysis.
- **Verdict**: APPROVE.
- **Notes**: Branch protection (require passing CI, dismiss stale approvals, safety-path review) must be enabled in GitHub repository settings; the workflow only provides the checks.

---

## RM-2026-11-06-06 — README and MCP tool manifest

- **Scope**: `README.md`, `docs/code-governance/mcp-tool-manifest.md`.
- **Spec alignment**: D3 (tool manifest) and D7/Section 4 README requirements — purpose/architecture, file organization, offline/live/full test commands, GitHub repo, blocking-gate design.
- **Architecture alignment**: Documentation only; no runtime change.
- **Code & test quality**: README now reflects the current repository and the six CI gates; the manifest covers roles, built-in tools, MCP status and enforcement.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-006.
- **Security & efficiency**: No credentials; documents default-deny and no-network rules.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-07 — D5 annotated opencode transcript

- **Scope**: `transcripts/ses_e5b6c3632ffek0gbuvm3op7JDQ.json`, `transcripts/60249509-qiutian.md`.
- **Spec alignment**: D5 — full raw agent-session transcript plus marked human interventions and rationale.
- **Architecture alignment**: Documentation artifact only; no runtime change.
- **Code & test quality**: Raw export parsed (269 messages); local home path normalized; secret-pattern scan clean; annotation covers plan rejection/approval, test approvals, weak-test rejection, two review-found defects, CI fix and D7 work.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-007.
- **Security & efficiency**: No credentials; local paths normalized; transcript intentionally retains prompts and tool results.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-08 — D6 report draft

- **Scope**: `Report.md` (draft).
- **Spec alignment**: D6 — project summary, team contributions, process quality evidence, AI-use and reflection placeholders.
- **Architecture alignment**: Documentation only; no runtime change.
- **Code & test quality**: Requirement counts, verification snapshot and defect evidence match the repository; team-only data is explicitly marked TODO.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-008.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE (draft; team must fill names/IDs/weights/reflections and reach the required length).

---

## RM-2026-11-06-09 — interface-alignment tests (red)

- **Scope**: `test/offline/test_guardrails_integration.py`, `test_guardrails_render_envelope.py` (9 new/updated tests).
- **Spec alignment**: Envelope claims/coverage/metrics, REQ-FR-004 runtime evidence, public `get_quality`/`write_quality_summary`, REQ-FR-007 render title/flag messages, prefetch window args.
- **Architecture alignment**: Tests exercise the documented public API and the documented envelope schema; no production change yet.
- **Code & test quality**: Fault assertions are explicit; `ruff --no-cache` passes; 9 tests are red for the documented-but-missing interfaces.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-009.
- **Security & efficiency**: No credentials; offline.
- **Verdict**: APPROVE (tests; interface alignment follows).

---

## RM-2026-11-06-10 — interface alignment implementation

- **Scope**: `guardrails/evidence.py`, `checks/degradation.py`, `wrap.py`, `render.py`, `ledger.py`, `__init__.py`, `sentiment_analyst.py`.
- **Spec alignment**: Envelope claims/coverage/metrics now match the design schema; D-4 price/headline checks receive evidence parsed from `get_verified_market_snapshot` and `get_news`; `get_quality`/`write_quality_summary` exist; render uses the contract title and `id: message` flags; prefetch records carry the analysis window.
- **Architecture alignment**: Guardrails still imports only standard library, `guardrails.*` and `dataflows.symbols`; no graph/agent-state import.
- **Code & test quality**: 9 new/updated tests; 56 integration/render tests pass; full offline 1367 passed with the 3 known macOS-only failures (DEBT-001); `ruff --no-cache` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-010.
- **Security & efficiency**: No credentials; evidence parsing is bounded and offline.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-11 — requirement/interface documentation audit

- **Scope**: `docs/req/requirements.yaml`, `docs/architecture/trace-matrix.md`, `memory-design.md`, `AGENTS.md`, `architecture-blueprint.md`, `README.md`, `Report.md`, transcript annotation, design report (outside repo).
- **Spec alignment**: requirement statuses now reflect evidence (23 verified, GOV-003 implemented as a CI gate); trace matrix, AGENTS interface/module notes, design-report status/coverage/run_checks/evidence clarifications, prefetch semantics and stale test counts are consistent with the code.
- **Architecture alignment**: no runtime change; documentation corrected to the implemented architecture.
- **Code & test quality**: requirements schema gate passes (25 valid); ruff passes; full offline remains 1367 passed with the 3 known macOS-only failures.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-011.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-12 — REQ-FR-009 three-call ledger test

- **Scope**: `test/offline/test_guardrails_ledger.py` (one test).
- **Spec alignment**: REQ-FR-009 fit criterion — 3/3 records with tool/args/outcome/vendor_chain on a 3-call synthetic trace.
- **Architecture alignment**: Test-only; exercises the existing `build_ledger`.
- **Code & test quality**: Three distinct tools, two ok and one unavailable sentinel; asserts all required record keys; 9 ledger tests pass; `ruff --no-cache` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-012.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE.

---

## RM-2026-11-06-13 — test-approval gate base handling

- **Scope**: `scripts/check_test_approval.py`.
- **Spec alignment**: REQ-GOV-001/D7 gate 1 — an already-merged guardrails test batch is an approval; a new PR's feat commit should not fail merely because the test commit is before the PR base.
- **Architecture alignment**: CI tooling only; no runtime change.
- **Code & test quality**: The gate now seeds `approved` from `git ls-tree` at the base ref; passes with both `HEAD~12` and the PR base `70fdc92`; `ruff --no-cache` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-06-013.
- **Security & efficiency**: No credentials.
- **Verdict**: APPROVE.

---

## RM-2026-11-11-01 — sentiment prefetch news D-4 test (red)

- **Scope**: `test/offline/test_guardrails_integration.py` (one test).
- **Spec alignment**: REQ-FR-004 — sentiment's prefetched news block must feed the headline check, not only tool messages.
- **Architecture alignment**: Uses the real sentiment factory with monkeypatched fetchers; no network.
- **Code & test quality**: MagicMock free-text LLM; fabricated quote vs one real headline; `ruff --no-cache` passes; red because `build_evidence` ignores prefetch records.
- **Operational metadata**: AI-use log entry AIU-2026-11-11-001.
- **Security & efficiency**: No credentials; offline.
- **Verdict**: APPROVE (test; prefetch evidence wiring follows).

---

## RM-2026-11-11-02 — sentiment prefetch news D-4 implementation

- **Scope**: `guardrails/evidence.py`, `guardrails/wrap.py`.
- **Spec alignment**: REQ-FR-004 — sentiment's prefetched news block now feeds the headline similarity check.
- **Architecture alignment**: Prefetch remains thread-local and is consumed once; evidence parsing does not persist report/vendor text.
- **Code & test quality**: `build_evidence(messages, prefetch=())` merges news prefetch details; wrapper consumes prefetch before evidence. 32 integration tests pass; full offline 1588 passed with the 3 known macOS-only failures (DEBT-001); `ruff --no-cache` passes.
- **Operational metadata**: AI-use log entry AIU-2026-11-11-002.
- **Security & efficiency**: No credentials; bounded prefetch detail parsing.
- **Verdict**: APPROVE.

---

## RM-2026-11-11-03 — remove deprecated cost requirement; complete GOV-003

- **Scope**: requirements registry, trace matrix, debt register, evaluation logbook, prompt version manifests, semantic gate and its tests, Report/design report.
- **Spec alignment**: The deprecated report-length budget requirement is removed from active planning. REQ-GOV-003 now has a complete mechanism: EVA baseline entry, `prompt_v1.0/v1.1` manifests, version-bump enforcement, and a gate test for prompt changes.
- **Architecture alignment**: Prompt text is unchanged; the version files are manifests, not a prompt rewrite. No runtime code changed.
- **Code & test quality**: `check_semantic_gate.py` now detects `prompts/` changes and embedded prompt-line changes; requires logbook EVA PASS plus a `prompt_v*.yaml` version change; 4 gate tests pass; requirements schema validates 24 entries.
- **Operational metadata**: AI-use log entry AIU-2026-11-11-003.
- **Security & efficiency**: No credentials; gate is offline.
- **Verdict**: APPROVE.

## RM-2026-11-17-S4-01 — Stage 4 Portfolio Manager fallback and approval review

- **Scope**: Stage 4 portfolio review modules and the Portfolio Manager structured-output fallback接点.
- **Spec alignment**: REQ-FR-011 through REQ-FR-015, REQ-INV-009, and Stage 5 Interface Contract v2.0.
- **Code and test quality**: deterministic approval, handoff validation, idempotent account application, future review, memory feedback, and one-owner fallback recording are covered by the focused suite. 124 focused tests pass.
- **Full regression**: 1627 offline tests pass. Three Windows-lock simulation tests fail on macOS because errno.EDEADLOCK is unavailable.
- **Open items**: final Stage 3 control/vote fields, full ReviewRecord admission, and live account adapter.
- **Operational metadata**: source-change AI-use entry must be appended from the real OpenCode implementation session.
- **Verdict**: APPROVE WITH OPEN INTEGRATION ITEMS.

## RM-2026-11-20-S4-02 — Stage 4 records and bounded memory admission

- **Scope**: `portfolio_review/records.py`, `review.py`, `memory.py`, the Stage 4 public exports and the new offline record/admission tests.
- **Spec alignment**: S4-M1 and S4-M2 are implemented with DecisionRecord/ReviewRecord persistence, fixed-window PENDING/REJECTED/ACCEPTED outcomes, duplicate admission protection, as-of filtering and reduction-only suggestions.
- **Architecture alignment**: The new records stay outside AgentState and do not recalculate Stage3 control/vote or grant execution authority. The existing TradingMemoryLog adapter remains compatible.
- **Code and test quality**: Ruff and requirements validation pass. The local focused Stage4/reliability suite reports 90 passed. The supplied master(6) snapshot reports 199 Stage3/Stage4 focused passes and 2,956 offline passes with three known macOS lock-test failures.
- **Operational metadata**: AI-use log entry AIU-2026-11-20-S4-003 records a genuine OpenCode review attempt that stopped at a provider server error. A successful designated-model review remains pending.
- **Open items**: live external account adapters, authenticated reviewer identity and benchmark-relative alpha remain outside the simulated Stage 4 boundary.
- **Verdict**: APPROVE WITH DESIGNATED-MODEL REVIEW PENDING.
---

## RM-2026-11-11-04 — Stage 1 design v2.2 and report

- **Scope**: English design report, Stage 1 report, offline demo; Chinese design report outside the repo updated to v2.2.
- **Spec alignment**: Design/report content matches the 24 verified requirements, the implemented interfaces, Stage 2 integration, 1592 tests and the D7 gates.
- **Architecture alignment**: Documentation and demo only; no runtime behaviour changed.
- **Code & test quality**: Demo script has no network and prints envelopes, summary, persistence and compaction; `ruff --no-cache` passes; full offline remains 1592 passed with the 3 known macOS-only failures.
- **Operational metadata**: AI-use log entry AIU-2026-11-11-004.
- **Security & efficiency**: No credentials; offline demo.
- **Verdict**: APPROVE.

## Stage 5 — Historical Review Summaries

The following records translate the supplied D4 handoff. Dates, verdicts and historical counts identify that handoff's development/review cycle; they are not claims that this documentation task reran those checks or obtained a new human approval. The later historical-source reruns have different counts and remain separate evidence. Current source and the frozen publication were independently checked during alignment; private review archives are not uploaded or asserted to be repository files.

### RM-2026-11-05-S5-M1 — Shared Reliability and Structured boundaries

- **Scope**: reliability, Structured Helper, configuration, Factory and M1/Structured tests; FR-001/002/003.
- **Spec alignment**: Safe categories only; per-request timeout; compatibility fallback only for unsupported Structured/definite parsing; runtime failures propagate.
- **Architecture alignment**: Existing signatures/callers; no Graph, State, Prompt or business-field changes.
- **Code/test evidence reported in the handoff**: Initial review found P0: bare JSONDecodeError can originate in a damaged SDK HTTP response, not model-text parsing. Real Adapter offline tests for chat/completions and responses subsequently required original exception propagation, zero free-text and zero fallback. Reported results: 109 related passes, 1326 full offline passes / 3 skips, Ruff passed. These are historical counts, not current acceptance totals.
- **Operational metadata**: The handoff cites separate test preapproval, execution and focused P0-fix records; those approvals are not recreated here.
- **Security/efficiency**: No raw exception/secrets in summaries; no ordinary LLM application retry.
- **Historical verdict**: CHANGES REQUIRED initially; the supplied record reports the focused repair/regression completed and later stages used that interface.
- **Related defect**: BUG-2026-11-05-01. No new Provider middleware.

### RM-2026-11-05-S5-M2 — CLI Audit and bounded Router recovery

- **Scope**: CLI Audit/run/main/stats, reliability, Router, Yahoo/Reddit and M2 tests; AUD-001 and FR-001/002/003.
- **Spec/architecture**: Four outcomes, safe atomic persistence, Scope isolation, run-shared budget, configured Vendor fallback, CLI-owned audit, no State/Graph/Hold changes.
- **Code/test evidence reported in the handoff**: Independent focused groups of 73 and 133, totaling 206 passes; Ruff/Diff passed. Development full regression was reported as 1373 passed / 3 skipped; it was not rerun by that reviewer.
- **Operational metadata**: Per-run identity, failed/interrupted paths and unknown SDK attempts/usage retained.
- **Security/efficiency**: No raw Prompt/Response/exception/secrets; default zero application retry; synchronized budget check/consume.
- **Historical verdict**: APPROVE (M2 independent review: PASS).
- **Boundary**: M2 shared audit and data recovery, not later integration or Candidate execution.

### RM-2026-11-07-S5-M3 — Read-only Baseline aggregation/comparison

- **Scope**: baseline.py, example Manifest, offline CLI and Baseline tests; BAS-001.
- **Spec/architecture**: Exact case_id pairing; failures/Pending retained; specified metrics; no external execution, rerun, price fetch or Decision Log write.
- **Code/test evidence reported in the handoff**: M3-T01–T10 preapproved with Red evidence, then all passed; full offline 1509 passed / 3 skipped; Ruff, Diff, CLI demonstration and AI-use preflight passed. Synthetic examples are not investment-performance evidence.
- **Operational metadata**: Three aggregation outputs; missing usage is not a reliable zero.
- **Security/efficiency**: Stored inputs only; no paid calls or price requests.
- **Historical verdict**: APPROVE (M3-C local delivery acceptance).
- **Limitation**: Later Original normalization is a separate input format; see DEBT-009.

### RM-2026-11-12-S5-M4-A — Independent P0/P1 integration review

- **Scope**: A1 default Decision Log artifact, A2 safe unknown exception-type diagnostics, A3 CLI persistence tests; Audit/reliability/run and corresponding tests.
- **Spec**: A1 permits only the validated default log reference; A2 accepts a bounded safe identifier; failed A3 outcomes must not have successful-run persistence effects.
- **Architecture**: No Memory/Settlement/Graph/Baseline rewrite; Audit JSON/Markdown share facts.
- **Code/test evidence reported in the handoff**: A1/A2 had no P0/P1. A3 P1: `_execute_analysis()` persisted the Decision Log and called checkpoint cleanup before outer terminal classification. Blank/invalid ratings could become pending entries before CLI reported failed. Four invalid outcomes were reproduced with real persistence.
- **Operational metadata**: That review was read-only and did not itself repair source; independent report/reproduction retained separately.
- **Security/efficiency**: A2 does not leak raw exceptions. A3 could contaminate seed/settlement inputs.
- **Historical verdict**: CHANGES REQUIRED (A3 P1 blocked M4 closure).
- **Related defect**: BUG-2026-11-12-01.

### RM-2026-11-13-S5-M4-C — P1 repair, regression and PR #11 preparation

- **Scope**: A3 pre-persistence validation, M4-B Research-to-Audit fallback cases and M4-C scope/gates; CLI run/audit, reliability and three tests.
- **Spec**: Only success/review_required enter existing successful persistence; invalid outcomes remain failed. Actual Structured-to-Free-text records once; same-route business Hold records zero.
- **Architecture**: Existing persistence calls reordered; Graph/State and other stages' business code unchanged. No new checkpoint recovery.
- **Code/test evidence reported in the handoff**: A3 Red 2 passed / 4 failed; Green 6 passed; related regression 205 passed. M4-C full offline 1616 passed / 0 failed / 3 skipped. Ruff, Diff, Compile, Pip, Export, Test Approval, Semantic and Permission checks passed.
- **Operational metadata**: Local AI-use gate initially failed because the compared commits did not contain the new log. Subsequent log preparation is separate; retained Git history includes the M4 merge `7d8cd57`. An earlier gate failure is not erased by a later pass.
- **Security/efficiency**: Safe diagnostics and actual-switch ownership retained; checker not modified.
- **Historical verdict**: APPROVE for implementation/local offline acceptance; the then-failed AI-use gate still required a compliant actual submission.
- **Boundary**: Local results do not establish live-provider, full Candidate or six-case paired-comparison completion.

### RM-2026-11-18-S5-FR003 — PM technical fallback audit wiring

- **Scope**: PM-local Structured-to-Free-text, shared record_fallback and audit tests; FR-003.
- **Spec**: One record before actual free-text; none for normal Structured or business HOLD/REVIEW; runtime errors propagate.
- **Architecture**: Existing recorder port and business return/Prompt preserved.
- **Code/test evidence**: The handoff reports the missing recorder repaired and a Codex code review passed. Current source contains PM-local wiring and M1 tests; current focused-test results are recorded separately. This does not recreate a historical independent review.
- **Operational/security**: Switches enter Stage 5 counters without Prompt/Response/raw exception data or an extra call.
- **Historical verdict**: APPROVE (FR-003 code review, as reported).
- **Related defect**: BUG-2026-11-17-03.

### RM-2026-11-20-S5-DOCS — Current documentation alignment

- **Scope**: D1–D4 English integration and Stage 5 identity mapping against master `60bd05684c14dcc8f4b27607b347ca05eccef37c`.
- **Identity**: Preserve 50 existing requirements; add 17 Stage 5 objects with conflict-free IDs. The Stage 5 draft DEBT-007 is renamed DEBT-009; Stage 4 DEBT-007 remains intact.
- **Evidence**: Frozen Manifest/CSV/summary match the supplied reference bytes. Original cases are 2024-03-15/2024-09-16; Candidate remains unexecuted and native strict Manifest validation remains failed for the normalized publication.
- **Governance**: The JSONC ordering documents last-match intent; actual native/OS enforcement is unverified. This task changes no checker or runtime behavior.
- **D5**: The user authorized submission of the existing local `transcripts/61023592-guoleilei.md` and `transcripts/ses_e6d33c50affesSjrDTepP1U84N.json` preserving their contents except for the subsequently requested Markdown trailing-space and JSON final-blank-line cleanup. The JSON is an edited, merged M1–M3 reading reference (227 + 713 + 491 message identities), with changed display identity/timestamps; it is not one unchanged native session and does not supply M4/M5 raw evidence. Its assistant metadata records custom-foundry/flash; the annotation model/session labels remain unreconciled. These limitations are retained explicitly rather than rewriting the supplied D5.
- **Current verdict**: ACCEPTED BY USER for the D1–D4 integration, translations, identity mapping, permissions and recorded validation. Final review explicitly excludes an AI-use Log change and authorizes commit/push of the documentation branch with the existing D5 files; PR creation/merge remain manual. The existing AI-use checker still requires a Log update for triggering document paths, so that machine gate remains unresolved without changing either the Log or checker. This final approval does not recreate historical approvals, certify D5 provenance, or claim hosted CI success.

---

## RM-2026-11-09-S2-01 — Stage 2 Research Manager output validation, 2-call budget, and Hold

- **Scope**: `src/tradingagents/agents/managers/research_manager.py`, `test/offline/test_research_*.py` (commits `8b6a43a`..`7ce7dea`; `REQ-INV-030`, `REQ-INV-031`).
- **Spec alignment**: validates structured `ResearchPlan` and ordered plain-text sections (`Recommendation`, `Rationale`, `Strategic Actions`), allows 1 repair with original research inputs, limits `structured -> text` switching, and emits programmatic Hold after a second content failure without logging technical fallback.
- **Architecture alignment**: keeps `research_enabled=False` backwards-compatible and propagates provider runtime exceptions unchanged to Stage 5.
- **Code & test quality**: test-first coverage distinguishes model-authored valid Hold from programmatic Hold (`could not be validated`); Ruff and offline regression pass.
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-09-S2-001` (`opencode`, `cityu/CS5351/DeepSeek-V4-Flash`, session `ses_e41ebff8effeRwwUyQhDx8zkux`).
- **Security & efficiency**: no credentials; Manager LLM calls strictly capped at `<=2`.
- **Verdict**: APPROVE.
- **Notes**: Initial Stage 2 Manager contract baseline (`pr1`).

---

## RM-2026-11-09-S2-02 — Stage 1 quality consumption and heading defect fixes

- **Scope**: `src/tradingagents/agents/research_support/quality.py`, `researchers/*.py`, `managers/research_manager.py`, Stage 2 quality tests (commits `34b1b68`..`d51690e`; `REQ-INV-027`, `REQ-FR-033`, `REQ-INV-030`).
- **Spec alignment**: consumes `state["analyst_quality"]` read-only via a shared evaluator, excludes readable `error` findings, limits `partial` to `supporting`, injects `render_quality_summary(state)` once per enhanced prompt, and verifies normal/Hold handoff into real Stage 3 Trader entrypoint.
- **Architecture alignment**: does not modify Stage 1 envelopes or reducer; keeps `research_enabled=False` inert.
- **Code & test quality**: human review caught and fixed four independent defects in dedicated commits (`dc45458` order-independent error precedence over malformed siblings & duplicate report labels; `f50eae1` embedded headings in body; `d51690e` standalone `\r` bypassing `re.MULTILINE`).
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-09-S2-002` (`ses_e4114f231ffeaIETQgGickCfGO`).
- **Security & efficiency**: no credentials; real Stage 1 `guard_analyst` + Stage 3 Trader offline checks pass.
- **Verdict**: APPROVE.
- **Notes**: Standalone CR normalization documented as `BUG-2026-11-09-S2-02`.

---

## RM-2026-11-17-S2-03 — Shared brief, future-date passage filter, and independent openings

- **Scope**: `src/tradingagents/agents/state.py`, `agents/research_support/research_state.py`, `researchers/*.py`, `test/offline/test_research_state.py` (commits `c7b0626`..`4d90e76`; `REQ-INV-028`, `REQ-FR-033`, `ARCH-EA-004`).
- **Spec alignment**: Bull creates `research_state` and `shared_brief` deterministically; Bear reuses the same snapshot; Bull and Bear open independently without seeing each other's opening (`openings` registered once per analyst).
- **Architecture alignment**: additive `research_state` field only in `state.py` per ADR-004.
- **Code & test quality**: review exposed future-date passage leaks (trailing/leading future segments and dual-date sentences) and multi-round duplicate opening registration; unified coordinate-level masking in `filter_future_passages` (`be59d34`) and single opening registration (`4d90e76`).
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-17-S2-003` (`ses_e179292d5ffe6yQXJ2iBcNBo7x`).
- **Security & efficiency**: eliminates lookahead leakage; deterministic `snapshot_id` SHA-256.
- **Verdict**: APPROVE.

---

## RM-2026-11-17-S2-04 — Structured opening claims and conservative fact verification

- **Scope**: `src/tradingagents/agents/research_support/{claims,fact_check}.py`, `test/offline/test_research_{claims,fact_check}.py` (commits `03496dd`..`cf26688`; `REQ-FR-034`).
- **Spec alignment**: enforces `OpeningClaim` fields (`text`, `kind`, `priority`, `evidence_ids`), single model call per turn (malformed output rejected without re-asking), and deterministic fact verification excluding conflicted/rejected claims from debate arguments.
- **Architecture alignment**: zero extra LLM calls for verification; keeps runtime errors fail-closed.
- **Code & test quality**: tightened verifier in `09d27ba` and `cf26688` to fix shared-span date misattribution, unitless-vs-`%` RSI matching, negated assertions passing, partial-check bypass on mixed sentences, and ambiguous dual-date attribution (`BUG-2026-11-17-S2-04`).
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-17-S2-004` (`ses_e173f7d2cffe4FEgI1ARXmp9H4`).
- **Security & efficiency**: deterministic offline verifier; single call per turn.
- **Verdict**: APPROVE.

---

## RM-2026-11-18-S2-05 — Per-turn claim limits, conservative deduplication, and citation counts

- **Scope**: `src/tradingagents/agents/research_support/claims.py`, `test/offline/test_research_claims_{limits,duplicates,counts}.py` (commits `4bd05de`..`987df65`; `REQ-FR-035`, PR #26 `ac4d691`).
- **Spec alignment**: caps new claims at `3`/turn and `600` chars/claim, deduplicates by stance + evidence ID set + conservative normalized text, and stores `unique_evidence_ids` separately from `total_citations`.
- **Architecture alignment**: keeps deduplication deterministic within `research_support/claims.py`.
- **Code & test quality**: follow-up fix commits resolved duplicates consuming budget, rejected claims registering as duplicate targets (`6d41418`), duplicate text entering debate (`96519db`), stripped comparison/unit/permille tokens, and unpersisted citation counts (`987df65`).
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-18-S2-005` (`ses_e166f5f35ffeuoBDhYakJ7tFeH`).
- **Security & efficiency**: prevents duplicate amplification in debate prompts.
- **Verdict**: APPROVE.

---

## RM-2026-11-18-S2-06 — Researcher structured compatibility fallback alignment

- **Scope**: `src/tradingagents/agents/research_support/claims.py`, `test/offline/test_research_claims.py` (commit `b2f6e33`; `REQ-INV-031`, PR #28 `ba52669`).
- **Spec alignment**: records Stage 5 `STRUCTURED_UNSUPPORTED` strictly at the researcher text-compatibility switch, leaving native success, malformed native replies (single-call reject), and runtime errors (fail-closed) unrecorded as fallback.
- **Architecture alignment**: reuses Stage 5 `record_fallback` contract without absorbing exceptions.
- **Code & test quality**: offline negative tests cover runtime errors, native success, malformed native output, and unsupported structured path; Ruff passes.
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-18-S2-006` (`ses_e13456767ffeq7H4bP3BFNKk8l`).
- **Security & efficiency**: no extra LLM calls; clean audit separation.
- **Verdict**: APPROVE.

---

## RM-2026-11-19-S2-07 — Envelope identity verification, brief reuse checks, and bounded cross rounds

- **Scope**: `researchers/*.py`, `research_support/{quality,research_state}.py`, `graph/{conditional_logic,trading_graph}.py`, `test/offline/test_research_{brief_reuse_validation,cross_rounds}.py` (commits `53ce91a`..`5dba5d2`; `REQ-SEC-002`, `REQ-INV-029`, `REQ-FR-036`, PR #29 `2e7cc7f`).
- **Spec alignment**: checks Stage 1 envelope identity (`schema_version==1.0`, `analyst`, `symbol`, `trade_date`, `report_md`), runs `validate_research_state` prior to LLM calls in Bull/Bear reuse paths, and executes `1..research_max_cross_rounds` (default `2`) complete cross rounds.
- **Architecture alignment**: preserves `RESEARCH_SCHEMA_VERSION` checkpoint signature; routes legacy enhanced snapshots missing `expected_actor` through cross rounds rather than skipping to Manager when legacy `max_debate_rounds=1` (`5dba5d2`).
- **Code & test quality**: human-selected explicit architecture choices (#1 reuse gate location, #2 explicit identity mismatch -> `excluded`); Ruff and full offline suite pass.
- **Operational metadata**: `docs/ai-use-log.yaml` entries `AIU-2026-11-18-S2-007` through `AIU-2026-11-19-S2-011` (`ses_e11eddec1ffexOmdmK84dR7GzK`).
- **Security & efficiency**: 0 LLM calls on invalid reused snapshots; prevents stale/cross-symbol envelope confusion.
- **Verdict**: APPROVE.

---

## RM-2026-11-19-S2-08 — Frozen assignments, structured responses, and deterministic cross prompts

- **Scope**: `research_support/{claims,research_state}.py`, `researchers/*.py`, `test/offline/test_research_{assignment*,cross_prompt*}.py` (commits `c67b5a7`..`ca46831`; `REQ-FR-036`, PR #30 `e242f2d`).
- **Spec alignment**: freezes up to 3 opposing claims per cross round (`high->medium->low`), validates `agree`/`oppose`/`unresolved` responses, updates `pending_claims`, and replaces raw debate history in cross prompts with deterministic summaries and per-claim linked excerpts only.
- **Architecture alignment**: rejected splitting opening vs cross-round Pydantic schemas after 8 Stage 3 full-pipeline replay tests failed; retained single `_ClaimsEnvelope` with optional `responses` (`625512a`).
- **Code & test quality**: removed full `shared_brief` dump and unresolved-as-accepted bug in cross prompts, restored opening/disabled prompt ordering (`ca46831`), and fixed test-side colon ID parsing.
- **Operational metadata**: `docs/ai-use-log.yaml` entries `AIU-2026-11-19-S2-012` through `AIU-2026-11-19-S2-015` (`ses_e11eddec1ffexOmdmK84dR7GzK`).
- **Security & efficiency**: bounds cross-round prompt context deterministically without extra model calls.
- **Verdict**: APPROVE.

---

## RM-2026-11-20-S2-09 — Manager evidence dispositions, direction consistency, and Stage 3/5 acceptance

- **Scope**: `src/tradingagents/agents/managers/research_manager.py`, `agents/research_support/{manager_plan,manager_validation,research_state}.py`, `test/offline/test_research_manager_*.py`, `test/offline/test_stage2_manager_acceptance.py` (commits `49cda5a`..`b6d1c6b`; `REQ-FR-037`, `REQ-INV-030`, `REQ-INV-031`, `ARCH-EA-004`, PR #31 `f6feb90`).
- **Spec alignment**: passes accepted claims, valid responses, all high-priority disposition targets, valid evidence IDs, and Stage 1 quality limits to Manager; validates `evidence_references`, mandatory non-blank high-priority dispositions, non-supporting directional backing, and 5-tier rating↔action mapping; converts to public `ResearchPlan` for Stage 3.
- **Architecture alignment**: **rejected AI placement** of `EnhancedResearchPlan` / `ManagerDisposition` in shared `agents/schemas.py` and moved both into `research_support/manager_plan.py` (`5092355`); unified core and enhanced validators while preserving the 2-call budget.
- **Code & test quality**: fixed hidden answered high-priority unresolved targets (`9742d3f`), fixed acceptance test passing a `list` instead of `records.append` to fallback recorder, and added real provider SDK `APIConnectionError` / `InternalServerError` tests (`f44ffe3`). At `b6d1c6b`, `ruff check --no-cache .` passes; 392 Stage 2 offline tests & 2,951 full offline tests pass (`108` subtests).
- **Operational metadata**: `docs/ai-use-log.yaml` entry `AIU-2026-11-20-S2-016` (`ses_e0ddd1c1bffefir2R49rj77Lsd`); raw `pr*.md` excluded from Git.
- **Security & efficiency**: no credentials; runtime exceptions propagate fail-closed (`free_text_calls == 0`).
- **Verdict**: APPROVE.
