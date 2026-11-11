# Stage 1 Report — Analyst-Layer Guardrails

**Author:** qiutian (60249509)
**Project:** CS5351 Agentic Software Engineering Project — TradingAgents Group 37
**Layer:** Stage 1, upstream analyst guardrails (market / sentiment / news / fundamentals)
**Code baseline:** team `master` `5656131`; Stage 1 implementation HEAD `9ab16ff`
**Date:** 2026-11-11

---

## 1. Scope and contribution

TradingAgents is a LangGraph multi-agent financial-analysis pipeline. Four
analyst subgraphs run in parallel and produce market, sentiment, news and
fundamentals reports; Bull/Bear researchers, a Research Manager, a Trader, a
three-role risk debate and a Portfolio Manager consume those reports.

My Stage 1 contribution is the **analyst-layer guardrails**. The layer makes the
data plane explicit and machine-readable:

- a deterministic ledger classifies every data fetch as `ok`, a router sentinel,
  a sentiment placeholder, an error, or an empty result;
- D-2/D-3/D-4 checks detect undeclared failures, directional conclusions on
  failed dimensions, and references to data that was never fetched;
- ID-3 checks explicit currency symbols/codes against the instrument's expected
  quote currency;
- each analyst produces a 12-field quality envelope in
  `state["analyst_quality"]`, with a reducer for parallel writes;
- `render_quality_summary(state)` provides a small, deterministic summary block
  with consumption rules for downstream prompts;
- quality files are persisted per analyst, a disabled mode is fully inert,
  analyst exceptions remain fail-closed, and send-time compaction reduces cost
  without mutating state or checkpoints.

The layer is delivered as one new package plus two purely additive wiring edits.
It does not rewrite report text, change graph topology, or modify the frozen
platform paths (`dataflows/**`, `llm_clients/**`, `tools.py`, `structured.py`,
`cli/**`, `default_config.py`).

---

## 2. Requirements

The authoritative registry is `docs/req/requirements.yaml`. It follows the
course's Appendix M catalogue: official prefixes (`REQ-FR-*`, `REQ-INV-*`,
`ARCH-EA-*`, `REQ-COST-*`, `REQ-GOV-*`), a fit criterion of **metric +
threshold + verification**, MoSCoW priority, `depends_on`, and an explicit
trade-off.

**Current state: 24/24 requirements verified** — 10 functional, 1 cost,
8 invariant, 2 architectural constraints and 3 governance requirements.

| Group | IDs | What they guarantee |
|---|---|---|
| Degradation | `REQ-FR-001`, `REQ-FR-002`, `REQ-FR-003`, `REQ-FR-004`, `REQ-FR-009` | Ledger recording/classification; D-2 declaration; D-3 same-paragraph direction; D-4 unsourced data |
| Currency | `REQ-FR-005` | ID-3 explicit-currency consistency; bare `$` exemption |
| Contract | `REQ-FR-006`, `REQ-FR-007`, `REQ-FR-008` | Envelope, summary + five RULES, persistence |
| Disabled mode | `REQ-FR-010` | `GUARDRAILS_ENABLED=false` leaves no state key, file or injection |
| Cost | `REQ-COST-001` | Send-time compaction with the latest result full and older results digested |
| Invariants | `REQ-INV-001`..`REQ-INV-008` | Report bytes, export surface, fail-closed, render safety, key stability, parallel merge, missing-not-healthy, render fidelity |
| Architecture | `ARCH-EA-001`, `ARCH-EA-002` | Only two additive wiring edits; platform boundary frozen |
| Governance | `REQ-GOV-001`..`REQ-GOV-003` | Test approval, AI-use log, prompt-change/semantic evaluation gate |

The requirements were not frozen after the first draft. An audit against the
design report, the Stage 2–5 documents and the Appendix M review material closed
eight gaps: D-1 was split into recording (`REQ-FR-009`) and classification
(`REQ-FR-001`); disabled mode, the platform boundary and render fidelity were
added; FR-006/007/008 were clarified; and the deferred scope was documented.
The deprecated report-length budget requirement was later removed from the
active registry, leaving the current 24 requirements. `REQ-GOV-003` is now a
complete mechanism: prompt version manifests, an evaluation baseline and a CI
gate that requires a new EVA PASS plus a version bump for any future prompt
change.

---

## 3. Architecture and interfaces

### 3.1 State channel

`state["analyst_quality"]` is an optional dict `{analyst: envelope}`. The four
parallel analysts write it; the reducer `{**left, **right}` merges by analyst
key; the subgraph export whitelist includes the key. The value is checkpointed
and read-only for downstream.

The envelope has exactly 12 JSON-serializable fields: `schema_version`,
`analyst`, `symbol`, `trade_date`, `status`, `report_md`, `claims`, `coverage`,
`provenance`, `findings`, `metrics`, `generated_at`. `status` is a separate
data-plane verdict (`ok / partial / missing / unknown`); `report_md` is a
byte-identical copy and is never injected into prompts.

### 3.2 Package and import direction

```
guardrails/
├── __init__.py   # public API
├── config.py     # GUARDRAILS_* environment flags
├── ledger.py     # classification, ledger recording, thread-local prefetch
├── envelope.py   # AnalystReportEnvelope / Finding
├── evidence.py   # snapshot/news evidence + currency resolution
├── context.py    # compact_for_send
├── wrap.py       # guard_analyst
├── checks/       # D-2/D-3/D-4 and ID-3
├── render.py     # render/get_quality/write_quality_summary
└── policy.py     # severity disposition + checker-crash info finding
```

Import direction is one-way: analysts -> guardrails -> standard library /
`dataflows.symbols`. Guardrails does not import the graph, the agent state or
other agent modules.

### 3.3 Public interface

- `guard_analyst(*, analyst, report_key, node, tools=())` — calls the node
  without catching exceptions; on a non-empty terminal report it adds the
  envelope and persists it; tool rounds, empty reports, bare state and disabled
  mode pass through unchanged.
- `render_quality_summary(state_or_quality)` — returns `""` when nothing needs
  flagging, otherwise a `## Data Quality Summary` block with the
  `Analyst | Status | Flags` table, five RULES and no report text; never raises.
- `get_quality(state)` / `write_quality_summary(quality, path=None)` — read the
  quality mapping and write the rendered block.
- `record_prefetch(analyst, source, block, *, window=())` — sentiment prefetch
  staging; the analysis window is preserved in `args.window`.
- `compact_for_send(messages)` — latest tool result full; older over-threshold
  results digested; original messages unchanged.
- `reset()` — clear thread-local prefetch staging for tests.

### 3.4 Downstream consumption

Stage 2 is integrated: `agents/research_support/quality.py` classifies each
analyst report as evidence/supporting/excluded/unverified, and the Bull/Bear
researchers and Research Manager inject `render_quality_summary(state)`. The
consumption rules are part of the block: missing dimensions are UNKNOWN and never
evidence; partial claims are lower weight and must cite provenance; an error
finding is treated as missing; the PM states which dimensions it relied on; an
absent block is not health. Trader and PM injection remains with the Stage 3/4
owners.

---

## 4. Process quality evidence

### 4.1 Test-first and human supervision

Every small feature followed the Test Approval Gate:

1. write the failing tests for the next requirement;
2. run them and show the expected red state;
3. obtain supervisor approval and commit the tests;
4. implement the minimal code;
5. run lint and the full offline suite;
6. the supervisor reviews and commits.

The supervisor rejected three render-fidelity tests because they only
substring-matched the whole block, and required table-row parsing with per-row
Status/Flags assertions. Review also found two real defects before merge: the
wrapper initially read only the current node's messages and missed tool results
held in `state`; and `take_turn` initially compacted only normal turns, not the
final WRAP-UP report turn. Both were covered by regression tests before the
fixes. A CI-only `I001` import-order failure exposed that a cached local
`ruff check .` can mask issues; the team now uses `ruff check --no-cache .`
locally.

### 4.2 Requirement volatility and ambiguity

- The audit closed eight requirement gaps, including splitting D-1 into
  recording and classification and adding disabled mode, the platform boundary
  and render fidelity.
- The boundary between Stage 1 and downstream integration was made explicit:
  Stage 1 delivers the data and renderer; each downstream stage owns its prompt
  injection.
- The deprecated report-length cost requirement was removed from active
  planning; the current registry is 24 requirements, all verified.
- `REQ-GOV-003` moved from a paper gate to a complete mechanism: the prompt
  manifests, the baseline evaluation record and the CI gate now agree.

### 4.3 Defect trends

| Defect | Detection | Class | Fix |
|---|---|---|---|
| Wrapper missed tool results stored in state | Supervisor review against the real node shape | Hidden dependency | Merge state + result histories with dedupe; regression test |
| WRAP-UP turn was not compacted | Supervisor review of `take_turn` | Coverage gap | Move compaction to function entry; regression test |
| CI `I001` masked by local ruff cache | GitHub CI | Environment/process | Import fix; use `ruff --no-cache` locally |
| Three macOS-only lock tests | Local baseline | Environment/test portability | DEBT-001; do not modify tests |

### 4.4 Co-evolution of artifacts

Requirements, ADR, invariants, trace matrix, review memos, debt register, bug
diary, CI gates, prompt manifests and the AI-use log were updated in the same
sprint as the code. The AI-use log records every AI-assisted batch with the
opencode agent, model, session, changed paths, verification and human review;
the review memo records each verdict; the annotated D5 transcript marks each
human intervention and its rationale.

### 4.5 What human oversight caught that the agent did not

- Three weak render-fidelity assertions that would have passed a stub.
- The result-first ledger bug that would have made D-1/D-2 blind in production.
- The missing WRAP-UP compaction that would have defeated the cost saving on the
  largest send.
- A cached-lint false green that only fresh CI exposed.
- Scope drift risks: the agent was stopped from expanding into frozen layers,
  and the downstream integration boundary was assigned to the owning stages.

---

## 5. Verification and evidence

- `ruff check --no-cache .`: pass.
- `python -m pytest test/offline`: **1592 passed + 3 known macOS-only failures**
  (DEBT-001; Linux CI unaffected).
- Requirements schema: **24/24 valid**, all `verified`; trace matrix has a row
  for every requirement.
- D7 gates: test approval, static/contract/permission, requirements schema,
  semantic evaluation, regression and AI-use log all run in CI and pass at base
  `5656131`.
- Stage 1 tests cover: ledger classification, D-2/D-3/D-4, ID-3, envelope
  contract, summary trigger/RULES/fidelity, persistence, disabled mode,
  fail-closed, checker crash fail-open, compaction (normal + WRAP-UP),
  public helpers, prefetch evidence and a full offline graph run with four
  envelopes and four quality files.
- Key commits: `d362258` (wrapper), `ade4556` (sentiment prefetch), `4385e2e`
  (compaction), `4bdd639` (interface alignment), `1477893` (sentiment D-4
  evidence), `9ab16ff` (GOV-003 + requirement cleanup).

---

## 6. Integration status

| Consumer | Status |
|---|---|
| Stage 2 Bull/Bear researchers | integrated: quality filtering + `render_quality_summary` |
| Stage 2 Research Manager | integrated: quality filtering + `render_quality_summary` |
| Stage 3 Trader | pending owner integration |
| Stage 4 Portfolio Manager | pending owner integration |
| Stage 5 audit/baseline | coordinated boundary: fail-closed; timeout owned by Stage 5; first audit version does not cover data-plane degradation (DEBT-004) |

---

## 7. Reflection

**What I owned.** I owned the Stage 1 analyst-layer guardrails end to end: the
requirements registry and traceability, the architecture decision for the
additive state channel, the deterministic checks, the envelope and renderer, the
wrapper and persistence, the compaction path, the CI gates, and the interface
handoff to Stage 2.

**What the agent did well.** The coding agent was effective at turning a precise
test contract into small, working increments. It handled the mechanical parts of
the work — pairing tool calls with results, producing JSON-safe envelopes,
building the render table, and running the offline suite — quickly and with
useful summaries. Keeping the work in small batches made review tractable.

**Where I had to intervene.** The most important interventions were not code
generation but review. I rejected three render-fidelity tests that only
substring-matched the block; they would have passed against a stub. I found that
the wrapper read only the current node's messages and would have missed tool
results stored in state, and that `take_turn` compacted only normal turns, not
the final WRAP-UP turn. Each became a regression test before the fix. I also had
to stop the agent from drifting into frozen layers and to make the downstream
integration boundary explicit.

**What I learned about supervising AI-generated code.** A green test suite is
not the same as a correct contract. The agent will implement exactly what the
tests assert, so weak assertions are the main risk. I now write tests that read
the actual table cells, inspect the real state shape, and assert negative cases.
I also learned to distrust cached local tooling: CI’s fresh install caught an
import-order error that a cached `ruff` run had hidden. The process change is
simple — use `--no-cache` locally and keep the CI gates blocking.

**One concrete decision I caught.** The result-first ledger defect was the most
dangerous: it would have made D-1/D-2 silently blind in production while all
unit tests passed. The fix was to merge state and result histories with message
identity dedupe, and the regression test reproduces the real node shape.

**What I would change next time.** I would define the public interface before
the first implementation batch, including the helpers (`get_quality`,
`write_quality_summary`) and the evidence path for D-4, rather than letting the
implementation and the design document drift. I would also run the semantic
evaluation gate on a real model earlier, even if the prompt text is unchanged,
so the evidence is ready before the deadline.

---

## 8. Limitations and future work

- Stage 3/4 prompt injection is owned by those stages; the Stage 1 interface is
  ready but the end-to-end quality block in Trader/PM is not yet visible.
- The semantic gate is implemented and tested, but no prompt text changed in
  this iteration, so no model-based semantic evaluation result exists.
- The layer does not absorb exceptions or implement timeouts; Stage 5 owns the
  single-request timeout under the fail-closed contract.
- The first audit version does not cover analyst data-plane degradation
  (DEBT-004); quality data remains in state/files for future Baseline work.
- The three macOS-only `test_cache_writes` failures are DEBT-001 and do not
  affect Linux CI.

---

## Appendix — Evidence map

| Requirement group | Primary tests |
|---|---|
| D-1 | `test_guardrails_ledger.py` |
| D-2/D-3/D-4 | `test_guardrails_degradation.py`, `test_guardrails_integration.py` |
| ID-3 | `test_guardrails_currency.py` |
| E-1/E-2/E-4 | `test_guardrails_render_envelope.py` |
| E-3 | `test_guardrails_integration.py` |
| X-1 | `test_guardrails_compaction.py` |
| Disabled | `test_guardrails_disabled.py` |
| Fail-closed | `test_guardrails_fail_closed.py` |
| Full graph | `test_guardrails_end_to_end.py` |
| GOV-003 | `test_semantic_gate.py` |
