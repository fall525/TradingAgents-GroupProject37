# Analyst-Layer Guardrails: Consolidated Requirements & Design Report

| | |
|---|---|
| Version | v2.2 (Stage 1 implementation complete) |
| Change | Requirement registry updated to **24 verified requirements**; interfaces aligned with the implementation (`get_quality`, `write_quality_summary`, `build_evidence`, envelope `claims/coverage/metrics`, contract render title and `id: message` flags, `record_prefetch(window=...)`); Stage 2 consumption, D7 gates, 1715 offline tests and commit evidence added; D-5 remains removed (fail-closed) |
| Date | 2026-11-11 |
| Code baseline | `TradingAgents-GroupProject37` @ `5656131` (Stage 1 implementation HEAD `9ab16ff`) |
| Course basis | CS5351 Project Requirement Sheet (D1/D2/D4/D7) |
| **Design boundary** | Core changes live in `agents/analysts/**` plus a new `guardrails/` package, with **two purely additive wiring edits** (`agents/state.py` field; `graph/setup.py` export-whitelist key). No existing call surface is changed. |

---

## 0. Scope and Boundary

This layer gives the four upstream analysts (market / sentiment / news /
fundamentals) three things:

1. **Deterministic quality checks** — explicit degradation, currency consistency,
   and detection of references to data that was never fetched;
2. **A quality contract** — a machine-readable envelope, a downstream summary,
   and consumption rules;
3. **Context and cost governance** — send-time compaction of older tool results.

Analyst runtime exceptions are **not absorbed** (fail-closed): they propagate
unchanged. The layer only handles data-plane degradation (router sentinels,
sentiment placeholders) and report-quality findings.

**Status (2026-11-11):** all 24 requirements are `verified`; the offline suite is
**1715 passed + 3 known macOS-only failures** (DEBT-001); all six D7 gates run
in CI; Stage 2's Bull/Bear researchers and Research Manager consume
`analyst_quality` and `render_quality_summary`.

### 0.1 Boundary conclusions

1. All changes are inside `agents/analysts/**` and the new `guardrails/` package;
2. The cross-layer export surface is preserved: `TOOLS` tuples, `WRAP_UP`,
   `create_*_analyst(llm)` and `take_turn(prompt, llm, tools, messages)`;
3. Quality data travels through an **additive state key**
   (`state["analyst_quality"]`, reducer-merged for parallel analysts) plus
   on-disk `quality/*.json` files;
4. Exactly two additive wiring edits are required: the `analyst_quality` field
   and its private reducer in `agents/state.py`, and one key in the
   `_analyst_graph()` output whitelist in `graph/setup.py`.

---

## 1. Consolidated Requirements

The authoritative registry is `docs/req/requirements.yaml`; every entry follows
the official Appendix M prefixes (`REQ-FR-*`, `REQ-INV-*`, `ARCH-EA-*`,
`REQ-COST-*`, `REQ-GOV-*`), a fit criterion of **metric + threshold +
verification**, a MoSCoW priority, `depends_on`, and an explicit trade-off.

**Current status: 24/24 verified** — 10 functional, 1 cost, 8 invariant,
2 architectural constraints, 3 governance requirements.

| Design alias | Official ID | Type | Priority | Status |
|---|---|---|---|---|
| D-1 classification | `REQ-FR-001` | functional | must | verified |
| D-1 recording | `REQ-FR-009` | functional | must | verified |
| D-2 | `REQ-FR-002` | functional | must | verified |
| D-3 | `REQ-FR-003` | functional | must | verified |
| D-4 | `REQ-FR-004` | functional | should | verified |
| ID-3 | `REQ-FR-005` | functional | should | verified |
| E-1 | `REQ-FR-006` | functional | must | verified |
| E-2 | `REQ-FR-007` | functional | must | verified |
| E-3 | `REQ-FR-008` | functional | should | verified |
| X-1 | `REQ-COST-001` | cost | must | verified |
| Disabled switch | `REQ-FR-010` | functional | must | verified |
| Report bytes unchanged | `REQ-INV-001` | invariant | must | verified |
| Export surface preserved | `REQ-INV-002` | invariant | must | verified |
| Fail-closed exceptions | `REQ-INV-003` | invariant | must | verified |
| Render never raises | `REQ-INV-004` | invariant | must | verified |
| Stable read-only keys | `REQ-INV-005` | invariant | must | verified |
| Parallel merge | `REQ-INV-006` | invariant | must | verified |
| Missing is not healthy | `REQ-INV-007` | invariant | must | verified |
| Summary fidelity | `REQ-INV-008` | invariant | must | verified |
| Additive wiring only | `ARCH-EA-001` | architectural constraint | must | verified |
| Frozen platform boundary | `ARCH-EA-002` | architectural constraint | must | verified |
| Test Approval Gate | `REQ-GOV-001` | governance | must | verified |
| AI-use log Gate | `REQ-GOV-002` | governance | must | verified |
| Prompt-change Gate | `REQ-GOV-003` | governance | must | verified |

### 1.1 Degradation checks (D-series)

| ID | Requirement | Deterministic rule | Severity |
|---|---|---|---|
| D-1 | Every data fetch is recorded | Pair `AIMessage.tool_calls` with `ToolMessage` by `tool_call_id`; classify as `ok`, `no_data_sentinel`, `unavailable_sentinel`, `unavailable_placeholder`, `error`, or `empty` | info |
| D-2 | Failed dimensions must be declared | If the ledger has a failed entry and the report lacks an English/Chinese declaration (`unavailable|no data|not available`, `无法获取|数据缺失|不可用`), emit D-2. `confidence=low` alone does not count for sentiment | error |
| D-3 | No directional conclusion for a failed dimension | A directional term (`bullish|bearish|看涨|看跌|超买|超卖|strong|weak`) in the same blank-line paragraph as the failed dimension keyword emits D-3 | warn |
| D-4 | No unsourced data references | Indicators must be in the 12-item whitelist and in an actual `get_indicators` call; reported prices must match the verified snapshot within 1%; quoted headlines must reach difflib 0.8 against fetched news | error |

### 1.2 Currency consistency (ID-3)

Expected currency by symbol suffix: `.HK -> HKD`, `.T -> JPY`, `.L -> GBp`,
`.SS/.SZ -> CNY`, `.TO -> CAD`, `.AX -> AUD`, `.NS -> INR`, `-USD -> USD`,
no suffix -> USD. An explicit symbol/code that conflicts with the expected
currency emits ID-3 (warn). A bare `$` is exempt for non-USD instruments.

### 1.3 Quality contract (E-series)

| ID | Requirement | Implementation |
|---|---|---|
| E-1 | Envelope contract | `AnalystReportEnvelope` with 12 JSON-serializable fields; `report_md` is a byte-identical copy and never injected into prompts |
| E-2 | Summary injection and consumption rules | `render_quality_summary` returns the table plus five RULES; trigger if any finding >= threshold or any status != ok; <= 300 tokens |
| E-3 | Persistence | `{results_dir}/{ticker}/quality/{analyst}.quality.json`; best-effort; `write_quality_summary` writes `{persist_dir}/quality/summary.md` |
| E-4 | Compatibility | Missing/malformed quality data returns `""`; render never raises |

### 1.4 Context/cost governance (X-1)

`take_turn` compacts the **sent** history: the latest tool result keeps its full
text; earlier results over `GUARDRAILS_COMPACT_THRESHOLD_CHARS` (default 2000)
become `<digest: first 400 ... [N chars omitted] ... last 400>`. State and
checkpoint keep the full text; both normal and WRAP-UP turns are compacted;
`GUARDRAILS_COMPACT=false` disables it.

### 1.5 Configuration

All configuration is via environment variables; `default_config.py` is not
modified.

| Variable | Default | Meaning |
|---|---|---|
| `GUARDRAILS_ENABLED` | `true` | Master switch; when false the wrapper/render/compaction are inert |
| `GUARDRAILS_MIN_SEVERITY_TO_INJECT` | `warn` | Injection floor |
| `GUARDRAILS_COMPACT` | `true` | Send-time compaction switch |
| `GUARDRAILS_COMPACT_THRESHOLD_CHARS` | `2000` | Per-result compaction threshold |
| `GUARDRAILS_PERSIST` / `GUARDRAILS_PERSIST_DIR` | `true` / empty | Persistence switch/root; empty root falls back to `TRADINGAGENTS_RESULTS_DIR`, then `~/.tradingagents/logs` |

---

## 2. Framework Design

### 2.1 Overview

```
TradingAgentsGraph
  ├─ four analyst subgraphs (parallel)
  │    ├─ Market / Sentiment / News / Fundamentals
  │    └─ guard_analyst: ledger -> checks -> envelope -> state + disk
  ├─ Bull / Bear Researcher        (Stage 2; consumes analyst_quality)
  ├─ Research Manager              (Stage 2; consumes analyst_quality)
  ├─ Trader                        (Stage 3; integration owned by Stage 3)
  ├─ Risk debate                   (Stage 3)
  └─ Portfolio Manager             (Stage 4; integration owned by Stage 4)
```

### 2.2 Package layout

```
guardrails/
├── __init__.py      # public API: classify, render_quality_summary, get_quality,
│                    # write_quality_summary, guard_analyst, record_prefetch, reset
├── config.py        # GUARDRAILS_* environment parsing
├── ledger.py        # tool-call parsing, six-class classification, thread-local prefetch
├── envelope.py      # AnalystReportEnvelope + Finding
├── evidence.py      # build_evidence() for snapshot/news + currency resolution
├── context.py       # compact_for_send()
├── wrap.py          # guard_analyst(): terminal grading, fail-closed
├── checks/
│   ├── __init__.py  # run_checks(analyst, report, ledger, evidence) -> Finding[]
│   ├── degradation.py   # D-2/D-3/D-4 (indicator whitelist lives here)
│   └── currency.py      # ID-3
├── render.py        # render_quality_summary / get_quality / write_quality_summary
└── policy.py        # severity disposition + CHECK-ERROR info finding (P-AN-5)
```

Import direction: `agents/analysts -> guardrails -> stdlib + dataflows.symbols`.
Guardrails must not import `graph/`, `agents/state.py`, or other agent modules.

### 2.3 Runtime sequence

```
Each analyst turn:
  guard_analyst entry
    1. call the inner node (exceptions are not caught; fail-closed)
    2. take_turn: compact_for_send -> LLM
  Terminal round (empty tool_calls, including WRAP_UP):
    4. parse the private message history -> ledger (six outcome classes)
    5. run D-2/D-3/D-4 checks + ID-3 -> findings; compute status
    6. build the envelope -> return {"analyst_quality": {analyst: envelope}}
       (subgraph export whitelist -> parent state; reducer merges four writers)
       + persist quality/{analyst}.quality.json
Downstream (after all four analysts):
    7. call render_quality_summary(state) when assembling prompts
```

Parallel safety: the four subgraphs write the same channel concurrently; the
state reducer merges by analyst key. Sentiment prefetch staging is
**thread-local and analyst-keyed**; `reset()` clears it for tests.

### 2.4 Requirement -> component -> test

| Requirement | Component | Verification |
|---|---|---|
| D-1 | `ledger.py` | `test_guardrails_ledger.py` |
| D-2/D-3/D-4 | `wrap.py`, `checks/degradation.py`, `evidence.py` | `test_guardrails_degradation.py`, `test_guardrails_integration.py` |
| ID-3 | `checks/currency.py`, `evidence.py` | `test_guardrails_currency.py` |
| E-1/E-4 | `envelope.py`, `wrap.py`, `agents/state.py` | `test_guardrails_render_envelope.py`, `test_guardrails_integration.py` |
| E-2 | `render.py` | `test_guardrails_render_envelope.py` |
| E-3 | `wrap.py`, `render.py` | `test_guardrails_integration.py` |
| X-1 | `context.py`, `turn.py` | `test_guardrails_compaction.py` |
| Disabled/fail-closed/full graph | `config.py`, `wrap.py`, analyst factories | `test_guardrails_disabled.py`, `test_guardrails_fail_closed.py`, `test_guardrails_end_to_end.py` |
| GOV-003 | `scripts/check_semantic_gate.py`, prompt manifests, logbook | `test_semantic_gate.py` |

---

## 3. Interface Design

### 3.1 Quality data: `state["analyst_quality"]`

The value is `{analyst: envelope}`. It is additive, checkpointed, and read-only
for downstream. Each envelope has exactly 12 fields:

| Field | Filled | Meaning |
|---|---|---|
| `schema_version` / `analyst` / `symbol` / `trade_date` | yes | identity |
| `status` | yes | `ok / partial / missing / unknown` |
| `report_md` | yes | byte-identical report copy; never injected |
| `claims` | yes | `analyzed_symbol` (stance is a future optional field) |
| `coverage` | yes | `sources` for sentiment; `dimensions` for the other three |
| `provenance` | yes | `tool / args / outcome / detail? / vendor_chain` per fetch |
| `findings` | yes | `{id, severity, message, evidence}`; includes D-* and ID-3 |
| `metrics` | yes (best effort) | `tool_calls`; token/wall-time can be added later |
| `generated_at` | yes | timestamp |

**Status semantics (deterministic, ledger input):**

- `unknown`: empty ledger (nothing to judge) or envelope build failure;
- `missing`: every ledger entry failed;
- `partial`: at least one failure and at least one success;
- `ok`: no failed entry.

### 3.2 Renderer

```python
def render_quality_summary(state_or_quality=None) -> str:
    """Return "" when nothing needs flagging, or a markdown block.

    Trigger: any finding severity >= GUARDRAILS_MIN_SEVERITY_TO_INJECT
    (default warn) OR any status != ok. The block starts with
    '## Data Quality Summary (deterministic, auto-generated)', contains the
    Analyst | Status | Flags table, five RULES lines, and never embeds report_md.
    It never raises.
    """
```

`get_quality(state)` returns `{analyst: envelope}` (or `{}`), and
`write_quality_summary(quality, path=None)` writes the rendered block
(default `{persist_dir}/quality/summary.md`).

### 3.3 Downstream integration

| File | Integration | Status |
|---|---|---|
| `agents/researchers/bull_researcher.py`, `bear_researcher.py` | `+ render_quality_summary(state)` and `evaluate_analyst_quality(...)` filtering | integrated (Stage 2) |
| `agents/managers/research_manager.py` | `+ render_quality_summary(state)` and quality filtering | integrated (Stage 2) |
| `agents/trader/trader.py` | `+ render_quality_summary(state)` at the report section | Stage 3 owner |
| `agents/managers/portfolio_manager.py` | `+ render_quality_summary(state)` before the decision | Stage 4 owner |

Consumption rules: missing dimensions are UNKNOWN and never evidence; partial
claims are lower weight and must cite provenance; an error-finding dimension is
treated as missing; the PM states which dimensions it relied on; absence of the
block is not health.

### 3.4 Internal interfaces

```python
def guard_analyst(*, analyst, report_key, node, tools=()) -> Callable
    # terminal-round grading; exceptions propagate unchanged (fail-closed);
    # bare state / empty report / disabled -> original result unchanged

def record_prefetch(analyst, source, block, *, window=()) -> None
    # sentiment prefetch staging; window stored in provenance args.window

def compact_for_send(messages) -> list
    # immutable send-time compaction (latest full, older digests)

def get_quality(state) -> dict
def write_quality_summary(quality, path=None) -> Path
def reset() -> None
```

`run_checks(analyst, report, ledger, evidence)` runs D-2/D-3/D-4 only. D-1
classification lives in `ledger.build_ledger`; ID-3 is invoked by
`guard_analyst` because it needs the instrument symbol. `build_evidence` parses
`get_verified_market_snapshot` and `get_news` ToolMessages (plus sentiment
prefetched news) into the price/headline evidence used by D-4.

### 3.5 Persistence and configuration

`quality/{analyst}.quality.json` contains the full envelope (`model_dump()`),
path-sanitized by `safe_ticker_component`; writes are best-effort. The persist
root falls back as described in §1.5.

---

## 4. Cross-Layer Impact

### 4.1 Two additive wiring edits

1. `agents/state.py`:

```python
def _merge_analyst_quality(left: dict | None, right: dict | None) -> dict:
    return {**(left or {}), **(right or {})}

class AgentState(MessagesState):
    ...
    analyst_quality: Annotated[dict, _merge_analyst_quality]
```

2. `graph/setup.py::_analyst_graph()`:

```python
output = TypedDict(
    f"{spec.key.capitalize()}Report",
    {spec.report_key: str, "analyst_quality": dict},
)
```

No existing key, signature, graph topology, or export is removed or renamed.

### 4.2 Consumers and protections

| Touched path | Consumer | Protection | Result |
|---|---|---|---|
| Four analyst factories | `graph/analyst_execution.py` reads `TOOLS` | `TOOLS`, factory signatures and node behaviour preserved; wrapper only at return | safe |
| `turn.py` | `graph/setup.py` imports `WRAP_UP`; analysts import `take_turn` | `WRAP_UP` and `take_turn` signature unchanged; compaction changes only sent content | safe |
| `agents/state.py` | graph modules import `AgentState` | additive field + private reducer | additive |
| `graph/setup.py` | no external caller | one key added to the subgraph whitelist | additive |
| Stage 2 quality integration | researchers/research manager read `analyst_quality` | read-only; Stage 2 owns filtering | integrated |
| `dataflows/**`, `llm_clients/**`, `tools.py`, `structured.py`, `cli/**`, `default_config.py` | platform | frozen; only `dataflows.symbols` is imported | unchanged |

### 4.3 Residual risks

1. Stage 3 (Trader) and Stage 4 (PM) prompt injection is still owned by those
   stages; the Stage 1 interface is ready.
2. The semantic gate enforces an EVA PASS + prompt-version bump for future
   prompt changes; no prompt text changed in this iteration, so no model-based
   evaluation was required.
3. Analyst exceptions remain fail-closed; the single-request timeout belongs to
   Stage 5.
4. Three macOS-only `test_cache_writes` failures are DEBT-001; Linux CI is
   unaffected.

---

## 5. Tests and Acceptance

| Test file (`test/offline/`, fake LLM, no network) | Coverage |
|---|---|
| `test_guardrails_ledger.py` | six outcome classes + three-call recording |
| `test_guardrails_degradation.py` | D-2/D-3/D-4 positives and clean negatives |
| `test_guardrails_currency.py` | suffix map, ID-3 conflicts, bare-dollar exemption |
| `test_guardrails_render_envelope.py` | envelope contract, trigger, RULES, budget, threshold, fidelity |
| `test_guardrails_integration.py` | wrapper, ledger/provenance, D-2/ID-3, persistence, evidence/D-4, public helpers, prefetch window, invariants, checker fail-open |
| `test_guardrails_disabled.py` | disabled mode is inert |
| `test_guardrails_fail_closed.py` | exceptions propagate unchanged |
| `test_guardrails_compaction.py` | X-1 normal and WRAP-UP turns |
| `test_guardrails_end_to_end.py` | full offline graph -> four envelopes + four files |
| `test_semantic_gate.py` | REQ-GOV-003 gate logic |

Current verification: `ruff check --no-cache .` passes; `pytest test/offline` =
**1715 passed + 3 known macOS-only failures**; the requirements registry is
24/24 verified; all D7 gates pass at base `5656131`.

**Demo-video material:** show a normal run with envelopes/summary/persistence; a
seeded missing-data run with partial/missing and D-2/D-3; a polluted report
fixture with the full findings list; and a compaction before/after comparison on
one fixed input.

---

## 6. Milestones and Status

| Milestone | Deliverable | Status |
|---|---|---|
| M1 skeleton | guardrails package + two additive wiring edits + D-1/D-2/D-3 + ID-3 + wrapper + tests | complete |
| M2 governance and verification | X-1 compaction + D-4 + evidence + tests | complete |
| M3 integration | Stage 2 consumes quality; Stage 3/4 owned by their stages; end-to-end tests + demo material | Stage 2 complete; Stage 3/4 pending owners |
| M4 freeze | stability, D7 gates, documentation, 24/24 verified | complete |

---

## 7. Implementation Evidence

### 7.1 Requirement status

- `docs/req/requirements.yaml`: 24/24 verified.
- `docs/architecture/trace-matrix.md`: every requirement has a component,
  verification and runtime monitor with a `verified` status.
- The deprecated report-length cost requirement is not present in the active
  registry, trace matrix, debt register or planning documents.

### 7.2 Interface-to-code mapping

| Interface | Module | Behaviour |
|---|---|---|
| `render_quality_summary` | `render.py` | trigger/title/table/5 RULES/`id: message` flags; accepts state or quality mapping; disabled -> `""`; never raises |
| `get_quality` | `render.py` | `{analyst: envelope}` or `{}` |
| `write_quality_summary` | `render.py` | writes the rendered block; default `{persist_dir}/quality/summary.md` |
| `guard_analyst` | `wrap.py` | terminal envelope, ledger, D-2/3/4, ID-3, persistence, disabled, fail-closed, checker crash fail-open |
| `build_ledger` | `ledger.py` | paired tool calls, six outcomes, full provenance fields |
| `record_prefetch` | `ledger.py` | thread-local staging with `args.window` |
| `build_evidence` | `evidence.py` | snapshot/news ToolMessages + sentiment prefetch news |
| `compact_for_send` | `context.py` | latest full, older digests, immutable, normal+WRAP-UP |

### 7.3 Commit and verification evidence

- Key commits: `d362258` (wrapper), `ade4556` (sentiment prefetch), `4385e2e`
  (compaction), `4bdd639` (interface alignment), `1477893` (sentiment D-4
  evidence), `9ab16ff` (GOV-003 + requirement cleanup).
- Current `dev/qiutian` HEAD `9ab16ff`; team master `5656131`.
- `ruff --no-cache` passes; `pytest test/offline` = 1715 passed + 3 known macOS
  failures; D7 gates pass.
- Stage 2 consumes `analyst_quality` through `agents/research_support/quality.py`
  and `render_quality_summary`; Stage 3/4 integration is owned by those stages.

### 7.4 Residual risks

1. Stage 3/4 downstream injection remains to be connected by their owners.
2. The semantic gate blocks unapproved prompt changes; no model-based evaluation
   was needed because no prompt text changed in this iteration.
3. The layer does not absorb exceptions or implement timeouts; Stage 5 owns the
   single-request timeout under the fail-closed contract.
4. DEBT-001 covers the three macOS-only lock-simulation tests.

---

## Appendix A — Design Basis (repository @5656131)

| Fact | Location |
|---|---|
| Analysts are parallel subgraphs; `output_schema` is an export whitelist | `graph/setup.py` |
| Analysts resend history; WRAP-UP flattens tool results | `agents/analysts/turn.py` |
| `TOOLS` consumed by graph; `WRAP_UP` imported by graph | `graph/analyst_execution.py`, `graph/setup.py` |
| Existing tests consume the analyst surface | `test_structured_agents.py`, `test_post_screen.py`, `test_graph_end_to_end.py` |
| Router sentinels and error layers | `dataflows/router.py`, `dataflows/errors.py` |
| Sentiment placeholders | `dataflows/vendors/stocktwits.py`, `vendors/reddit.py` |
| Verified snapshot | `dataflows/vendors/yahoo/snapshot.py` |
| Downstream quality consumers | `agents/research_support/quality.py`, `agents/researchers/*`, `agents/managers/research_manager.py` |

## Appendix B — Original Ideas to Final Requirements

| Original idea | Destination |
|---|---|
| Explicit degradation (1.1–1.3) | D-1 / D-2 / D-3 / D-4 |
| Identity/currency consistency | ID-3 |
| Coverage/cost concern | X-1 |
| Downstream delivery contract | E-1..E-4 |
| Token statistics | envelope.metrics (best effort) |

## Appendix C — Document History

This report supersedes the archived requirements, interface, bilingual and
token/fault design notes in `archive-docs/`. It is the current Stage 1
requirements and design reference.
