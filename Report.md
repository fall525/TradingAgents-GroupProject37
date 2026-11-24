# CS5351 Agentic Software Engineering Project — Team Report

> Technical review draft. This report documents the Stage 1 analyst guardrails
> and shared governance evidence. Team membership details, agreed contribution
> weights and individual reflections remain incomplete. The Stage 3 technical
> report and confirmed author details are in `docs/stage03/`.

## 1. Project overview

TradingAgents is a multi-agent financial-analysis application. Given a ticker
and a trade date, it produces a five-tier rating (Buy / Overweight / Hold /
Underweight / Sell) and the analyst reports, research debate, trader proposal and
portfolio decision that support the rating. The application is built as a
LangGraph workflow: four upstream analysts run in parallel, followed by
Bull/Bear researchers, a Research Manager, a Trader, a three-role risk debate
and a Portfolio Manager.

The team's Stage 1 contribution is the **analyst-layer guardrails**. The four
analysts (market, sentiment, news, fundamentals) now produce a deterministic
quality envelope in addition to their reports. The envelope records the
data-plane status, findings, coverage and provenance; parallel writes are merged
by a state reducer and surfaced to downstream consumers through
`state["analyst_quality"]` and `render_quality_summary(state)`. The layer checks
degradation (D-2/D-3), unsourced data (D-4) and currency consistency (ID-3),
persists quality files, supports a fully inert disabled mode, keeps analyst
exceptions fail-closed, and compacts send-time context without changing the
state/checkpoint or the report bytes.

## 2. Team composition and relative contributions

The team's approved membership details and relative contribution weights have
not been consolidated in this report. The Stage 3 author details below are
recorded in `docs/stage03/Stage03_Author_EN.md`. Other member details and their
weights remain pending team confirmation. The course uses an average
contribution of 1.0, with lower or higher weights reflecting the team's agreed
assessment.

| Member | Student ID | Main responsibilities | Relative contribution |
|---|---|---|---|
| qiutian | 60249509 | Stage 1 analyst guardrails: requirements, ADR-002, implementation, tests, CI | Not recorded |
| dengrui | 60189508 | Stage 2 Bull/Bear research & Research Manager: requirements, ADR-004, implementation, offline tests, AI-use log | Not recorded |
| Cun Zhuohong | 60580313 | Stage 3: Trader and Risk Analysis. Stage 3–4 interface integration, system-wide code review | 1.0 |
| shizhongqi | 60414267 | Stage 4 portfolio manager / memory | Not recorded |
| Pending team confirmation | Pending team confirmation | Stage 5 audit / baseline / reporting | Not recorded |

The final contribution assessment requires agreed weights that sum to the
number of members, supported by commits, reviews and transcripts. That
assessment remains outstanding in this review draft.

## 3. Software engineering process

### 3.1 Requirements engineering

We used a machine-readable requirements registry
(`docs/req/requirements.yaml`) validated against `docs/req/req-schema.json`. Each
entry follows the course's Appendix M catalogue: official ID prefixes
(`REQ-FR-*`, `REQ-INV-*`, `ARCH-EA-*`, `REQ-COST-*`, `REQ-GOV-*`), a fit
criterion of the form **metric + threshold + verification**, a MoSCoW priority,
an explicit `depends_on` list and an explicit trade-off. The original Stage 1
registry contains 24 requirements: 10 functional, 1 cost, 8 invariant,
2 architectural constraint and 3 governance entries. The shared registry now
retains those entries and appends 18 Stage 3 requirements, for 42 in total.
Appendix A retains the Stage 1 counts.

The requirements were not written once and frozen. A structured audit against
the design report, the team's Stage 2–5 documents and the Appendix M review
material closed eight gaps: D-1 was split into recording (`REQ-FR-009`) and
classification (`REQ-FR-001`); disabled mode (`REQ-FR-010`), the platform
boundary (`ARCH-EA-002`) and render fidelity (`REQ-INV-008`) were added;
FR-006/007/008 were clarified; and the deferred scope (prompt-injection,
temporal consistency, other ID checks, and the removed D-5) was documented
instead of silently omitted.

### 3.2 Architecture

ADR-002 records the chosen architecture: a **purely additive** `analyst_quality`
state key with a merge reducer, plus one key in each analyst subgraph's export
whitelist. The alternatives (an in-process registry; wrapping a parent-graph
node) were evaluated and rejected because they lose checkpoint persistence or
expand the graph-layer surface. The decision deliberately freezes the platform
boundary (`dataflows/**`, `llm_clients/**`, `agents/tools.py`,
`agents/structured.py`, `cli/**`, `default_config.py`) and keeps
`TOOLS`, `WRAP_UP`, `create_*_analyst(llm)` and
`take_turn(prompt, llm, tools, messages)` unchanged.

The layer is delivered as one package (`src/tradingagents/guardrails/`) with one
responsibility per module: ledger and prefetch staging, envelope contract,
deterministic checks, evidence/currency resolution, send-time compaction,
grading wrapper, policy and rendering. Import direction is one-way:
analysts → guardrails → standard library/dataflows; guardrails does not import
the graph, the agent state or other agent modules.

### 3.3 Test-first development and human supervision

Every feature followed the Test Approval Gate:

1. write the failing tests for the next small requirement;
2. run them and show the expected red state;
3. obtain supervisor approval and commit the tests;
4. implement the minimal code;
5. run lint and the full offline suite; report the diff and results;
6. the supervisor reviews and commits.

The supervisor rejected three render-fidelity tests because they only
substring-matched the whole summary block, and required table-row parsing with
per-row Status/Flags assertions. Review also found two real defects before
merge: the wrapper initially read only the current node's messages and missed
tool results held in `state`; and `take_turn` initially compacted only normal
turns, not the final WRAP-UP report turn. Both were covered by regression tests
before the fixes. A CI-only `I001` import-order failure also exposed that a
cached local `ruff check .` can mask issues; the team now uses
`ruff check --no-cache .` locally.

### 3.4 Verification

Verification has three tiers:

- **Structural**: `ruff check --no-cache .`, `pip check`, `compileall`, the
  export-surface gate and the permission/frozen-path gate.
- **Regression**: the complete offline suite. The historical Stage 1 snapshot
  recorded 1715 passed and three known macOS-only `test_cache_writes` failures
  caused by the missing `errno.EDEADLOCK` (DEBT-001). Current integrated-source
  results, interpreter versions and platform qualifications are recorded
  separately in `docs/stage03/governance/delivery-manifest.json`.
- **Behavioural**: fixed-sample positive/negative tests for every requirement
  and invariant, including a full offline scripted graph run that asserts four
  quality envelopes and four persisted quality files.

The trace matrix maps every requirement to its enforcing component, test and
runtime monitor. Invariants have dedicated tests that fail when the invariant is
violated (report bytes, export surface, fail-closed, render safety, key
stability, parallel merge, missing-not-healthy, render fidelity).

### 3.5 CI blocking gates

The GitHub workflow implements the six D7 gates: test approval (commit-order
check), static analysis/contract/API-surface/permission checks, requirements
schema validation, prompt semantic-evaluation gate, full regression suite, and
the AI-use log gate. Branch protection must additionally require the `checks`
job and human review for safety-critical paths; that part is a repository
setting.

### 3.6 Stage 4 — Portfolio Management

Stage 4 addresses the gap between a Portfolio Manager's textual rating and a
safe, reproducible portfolio action. The upstream Trader and risk discussion
provides a direction and proposal, but it does not provide an application
quantity. The Stage 4 design therefore treats the handoff, account snapshot,
price, baseline rule, and portfolio limits as explicit inputs to a
deterministic approval boundary. The main architectural drivers were
explainability, fail-closed behaviour, idempotent simulated-account updates,
and compatibility with the existing Portfolio Manager output fields.

The handoff boundary is implemented in
src/tradingagents/portfolio_review/handoff.py. A valid receipt uses the
stage3.portfolio_handoff.v1 contract, has READY status, an ISO trade date, a
stock asset type, an unambiguous BUY, SELL, or HOLD direction, a non-empty
proposal, and execution_authorized=false. The receipt also carries a
fingerprint for traceability. The compatibility path can derive a normalized
receipt from the current state when an explicit handoff is unavailable. It
does not guess an action from ambiguous prose. A malformed or execution
authorized handoff is rejected before account application.

The deterministic approval design is separated into snapshot validation,
reference sizing, and hard-limit application. For a BUY direction, the
Rule-based Reference quantity is based on the supplied alpha_buy rule and the
account value, with available cash preventing an implicit overdraft. For a
SELL direction, alpha_sell is applied to the existing shares, so the
reference quantity cannot create a short position. HOLD has zero reference
quantity. The approval engine then applies the configured transaction amount,
concentration, cash reserve, and existing-share limits. It returns the
approval status, reference quantity, approved quantity, candidate limits,
binding constraints, rule version, input record, and account-after values.
The explanation is generated from the calculation, so a later language-model
response does not invent why a quantity was reduced.

The account boundary uses AccountSnapshot and AccountStore. A snapshot
contains the symbol, currency, cash, shares, price, price timestamp, data
sources, input mode, snapshot ID, and account version. The pipeline compares
the snapshot symbol and UTC date with the handoff before sizing. AccountStore
uses a request key based on the symbol and snapshot ID, checks the expected
account version, and writes through a temporary file replacement. Replaying
the same result returns an idempotent result. A changed duplicate or stale
account version raises an error. This design keeps approval pure and makes
account application an explicit, testable operation.

Future review is implemented as a separate primitive. FutureRunReview
classifies an approved outcome as ACTUAL when an actual quantity is supplied,
REFERENCE when the approved action is executable without an actual quantity,
and HOLD when the action or approved quantity produces no transaction. BUY and
SELL returns use direction-correct signs, while HOLD returns zero. The memory
adapter validates a non-empty reflection and delegates the result to the
existing TradingMemoryLog interface. This avoids introducing a second memory
store or changing the graph state shape. Full future-window admission,
ReviewRecord persistence, benchmark alpha, and reduction-only memory
suggestions remain explicit follow-up interfaces.

The Stage 5 contract exposed a second integration boundary. The Portfolio
Manager retained a local structured-to-free-text fallback branch instead of
using the complete shared helper. The branch now records exactly one
technical fallback event before the free-text call. It uses
STRUCTURED_UNSUPPORTED when structured output is unavailable and SCHEMA_PARSE
when the structured result is empty or explicitly unparseable. Timeout,
authentication, rate-limit, network, and unknown runtime exceptions continue
to propagate. The PM prompt, final_trade_decision, final_rating, and
AgentState remain compatible.

Verification uses deterministic offline fixtures. The focused Stage 4 and
reliability suite passes 124 tests. Ruff and compileall pass for the changed
source and test files. The full offline suite in the current master passes
1627 tests and reports three known macOS failures in Windows-lock simulation
tests because errno.EDEADLOCK is unavailable on macOS. The tests cover
constrained BUY sizing, SELL limits, handoff fingerprints, symbol and date
checks, idempotent account replay, stale versions, Actual/Reference/HOLD
classification, memory feedback, and the single-owner fallback event.

The integrated Stage 3 receiving bridge now supplies the validated control and
vote boundary. DecisionRecord and ReviewRecord persistence, fixed-window
admission and reduction-only historical influence are implemented in the Stage
4 package. Live external account adapters, reviewer authentication and
benchmark-relative alpha remain application-level follow-up boundaries.

### Stage 4 completion addendum

The Stage 4 path now persists immutable DecisionRecord and ReviewRecord values,
including the full numerical decision basis. Fixed-window review produces
explicit PENDING, REJECTED and ACCEPTED outcomes for Actual, Reference and HOLD
scenarios. Accepted reviews are deduplicated and filtered by decision and
evaluation dates before they can influence a later candidate. The memory
suggestion keeps the current direction, can only reduce quantity, and remains
within the existing hard limit. The supplied master(6) snapshot passes 199
focused Stage3/Stage4 cases and 2,956 offline tests with the three known macOS
failures in Windows-only lock simulation tests. The local checkout reproduces
90 focused Stage4 cases and 1,722 offline passes, with the same three macOS
failures plus one sandbox cleanup failure in `test_no_data_handling.py`. Live
external account adapters,
authenticated reviewer identity and benchmark-relative alpha remain application
boundaries.

### 3.7 Stage 2 — Bull/Bear Research and Research Manager (Team Outline §3.2)

In the baseline TradingAgents workflow, Bull and Bear researchers debate over
raw conversational history without inspecting Stage 1 `analyst_quality`,
filtering future-dated passages, checking quantitative claims, or validating
Research Manager output before handing `investment_plan` to Stage 3. These
weaknesses exposed downstream trading decisions to three concrete failure modes:
corrupted or lookahead-leaked analyst text could serve as directional evidence,
debates expanded prompts unchecked without structured accountability, and
malformed Manager prose or provider runtime errors could silently bypass
format contracts or fabricate a Hold decision. Stage 2 addresses these gaps
through fourteen requirements (`REQ-INV-027`–`032`, `REQ-FR-033`–`037`,
`ARCH-EA-004`, `REQ-SEC-002`, and `REQ-COST-004`) governed by four overriding
architectural drivers: evidence integrity across Stage 1 handoffs, bounded
context and model-call budgets, strict schema compatibility with Stage 3, and
fail-closed separation between business content repairs and Stage 5 runtime
exceptions, while keeping baseline behavior unchanged when `research_enabled`
remains `False` (`REQ-INV-032`).

Following Attribute-Driven Design (`ADR-004`), three candidate architectures were
evaluated: prompt-only free-text debate (Option A), bounded deterministic
structured cross-rounds with an isolated Manager validator (Option B, chosen),
and adaptive LLM-driven convergence with crash-resumable execution (Option C).
Option B best balanced deterministic invariant enforcement against sprint
complexity, isolating three consequential design decisions. First, rather than
replaying raw debate history or even a compressed prior-turn prose recap, Bull
deterministically builds a versioned `research_state` snapshot (`snapshot_id`
via SHA-256) and `shared_brief` after masking future-dated passages in original
report coordinates (`REQ-INV-028`), Bear validates and reuses that exact
snapshot in the researcher reuse path prior to any LLM call rather than inside
`build_research_state` (`REQ-INV-029`), and cross-round prompts inject only
compact accepted summaries, frozen opposing assignments, Stage 1 quality limits,
and literal brief excerpts resolved strictly by each claim's `evidence_ids`
without synthesizing text for unknown IDs (`REQ-FR-033`, `REQ-FR-036`). Second,
explicit Stage 1 envelope identity conflicts (`schema_version`, `analyst`,
`symbol`, `trade_date`, or byte-exact `report_md`) classify as `excluded` while
missing metadata classifies as `unverified` and readable `severity=error`
findings override malformed sibling findings regardless of list order
(`REQ-INV-027`, `REQ-SEC-002`). Third, to protect cross-stage ownership
(`ARCH-EA-004`), internal Manager models (`EnhancedResearchPlan`,
`ManagerDisposition`) live privately inside `research_support/manager_plan.py`
instead of shared `agents/schemas.py`, and researcher structured output retains
a single `_ClaimsEnvelope` with optional `responses` so Stage 3 replay test
doubles remain compatible.

Stage 2 instantiates these decisions cleanly across dedicated modules and
minimal additive graph hooks. `src/tradingagents/agents/research_support/quality.py`
reads `state["analyst_quality"]` read-only and never mutates Stage 1 reports
or Stage 1's reducer. `research_support/research_state.py` builds the shared
brief, registers independent openings exactly once per researcher, freezes up to
three opposing claims per round ordered by `high` to `low` priority and
discovery order across at most two complete cross rounds, tracks `agree`,
`oppose`, and `unresolved` assignment responses (logging `missing`, `duplicate`,
`invalid`, and `unknown` anomalies rather than dropping them), updates
`pending_claims`, and assembles deterministic cross prompts while leaving
`investment_debate_state.history`, raw `original_reply`, rejected claims, and
duplicates in state solely for audit. `research_support/claims.py` and
`fact_check.py` enforce single-call structured extraction, per-turn caps (three
new claims, 600 characters each), conservative deduplication preserving
comparison operators, units, and permille signs without letting duplicates or
rejected items poison budgets or targets, separate unique versus total citation
counts, and deterministic checks over prices, RSI, units, dates, negations, and
residual assertions (`REQ-FR-034`, `REQ-FR-035`). `research_manager.py` and
`manager_validation.py` enforce evidence-reference validity, mandatory non-blank
dispositions for every high-priority accepted or unresolved claim (including
already-answered high unresolved claims exposed via `Required dispositions`),
non-supporting directional backing, and five-tier recommendation-to-action
consistency (`REQ-FR-037`). Content failures allow one same-path repair before
emitting a programmatic three-section Hold (`<=2` LLM calls, zero technical
fallback logs), whereas provider runtime exceptions propagate unchanged to
Stage 5 and `record_fallback` captures eligible technical switches only
(`REQ-INV-030`, `REQ-INV-031`). Only three shared files carry additive Stage 2
wiring (`state.py`, `conditional_logic.py` decoupling `research_max_cross_rounds`
from legacy `max_debate_rounds`, and `trading_graph.py` folding
`RESEARCH_SCHEMA_VERSION` into checkpoint signatures).

Implementation proceeded using `opencode` (`cityu/CS5351/DeepSeek-V4-Flash`)
across nine incremental PR batches (`pr1`–`pr9`, `AIU-2026-11-09-S2-001` through
`AIU-2026-11-20-S2-016`), merged through PR #31 (`f6feb90`) on baseline
`b6d1c6b`. Human supervision enforced explicit architectural option selection,
test-first gating, and boundary inspection. Review and negative tests uncovered
and fixed 21 real defects in dedicated `fix:` commits without rewriting history:
malformed findings masking readable errors (`dc45458`), standalone `\r`
bypassing duplicate-heading checks (`d51690e`), coordinate lookahead leaks
(`be59d34`), date/unit/negation fact-check gaps (`09d27ba`, `cf26688`),
duplicates poisoning budgets or dropping comparison operators (`6d41418`,
`96519db`, `987df65`), legacy snapshots skipping cross rounds (`5dba5d2`), a
split cross-round schema breaking eight Stage 3 replay tests (`625512a`),
internal Manager schemas polluting shared `schemas.py` (`5092355`), hidden
answered disposition targets (`9742d3f`), and an acceptance test passing a
`list` instead of `records.append` to the fallback recorder.

Local offline verification on `dev/dengrui` @ `b6d1c6b` (prior to PR #32–#35)
passed Ruff (`--no-cache`), all **392 focused Stage 2 tests** across 19
deterministic modules (`test/offline/test_research_*.py` and
`test/offline/test_stage2_manager_acceptance.py`), and **2,951 full offline
tests** (`108` subtests), including real Stage 1 `guard_analyst`, real Stage 3
`Stage3Guard`/Trader handoffs, and real provider SDK `APIConnectionError` /
`InternalServerError` failure paths (`f44ffe3`). These offline results do not
establish live-market accuracy, measured Candidate-versus-Baseline token
savings, or post-PR-#35 merged CI pass status. Four explicit boundaries remain
deferred (`DEBT-011`–`DEBT-014`): empirical token/latency benchmarking
(`REQ-COST-004`) and Bull/Bear order-swap experiments, adaptive convergence
early-stopping and global semantic deduplication, automatic export of
`research_state` into final audit JSON alongside post-crash `exactly-once`
resume, and general natural-language semantic fact checking or a whole-run
global deadline.

### 3.8 Stage 3 — Trader, Risk Discussion, and Controlled Handoff

In the existing graph, the Trader read the Research Manager’s `investment_plan`. The Portfolio Manager received the proposal after three risk analysts had a chance to discuss it. What counted as complete was unclear. A Trader reply could give two conflicting actions, and a debate could last several turns even if one analyst never spoke. We kept the agents and research interface specified in the Stage 3 integration ADR. We checked each contribution before updating shared state. Stage 4 retained ownership of account inputs and responsibility for calculating share quantities.

The Trader proposes Buy, Hold, or Sell. The guard looks for explicit action declarations in the visible reply, including any in Markdown lists, and checks that they all agree. This still leaves room for a Trader recommending Buy to discuss reasons to sell. In each risk round, the Aggressive analyst speaks first. The Conservative analyst follows, then the Neutral analyst. The guard checks the speaker and the turn count. Each speaker must append the same new argument to their own history and to the shared debate, leaving earlier speeches intact. The checkpoint tests interrupt a debate, resume it, and check that the speeches already made are still there.

Stage 3 reads the four analyst reports with any quality envelopes from Stage 1. If a report has an error-level finding, its original text stays in shared state. Stage 3 leaves it out of the evidence it sends to the Trader and risk analysts.

Voting is off by default. When voting is enabled, each risk analyst casts one ballot after the last round. If quality metadata is present, a Buy or Sell ballot must cite an `ok` report. Some older runs lack quality metadata. Under the compatible policy, a directional ballot in those runs must cite two distinct available report fields. The handoff receipt flags the evidence for portfolio review. The votes have equal weight by default. The code counts them without another model call, and a tie stops the handoff. If the vote changes the Trader’s direction, the revised proposal drops the original entry, stop, and sizing guidance. The receipt flags it for review.

With or without a vote, the receiver validates a `stage3.portfolio_handoff.v1` receipt before calling the Portfolio Manager. The receipt records the original and current directions, the quality of the evidence, and reasons for review. The manager reads the proposal and debate history from the existing text fields. Its judgment changes the debate state. To keep a record of what the manager received, the receiver saves the original receipt and risk snapshot under `risk_debate_state["stage3_handoff"]`. The approval code can check them using the saved run settings. The receipt carries `execution_authorized=false`. After the manager gives its judgment, a separate Stage 4 call calculates the simulated quantity. It uses the account snapshot, quote, sizing rule, portfolio limits, and any required business review.

## 4. Process quality evidence

### 4.1 Requirement volatility and ambiguity

- The 24 Stage 1 requirements retain their verified registry status; the Stage 1 cost requirement is REQ-COST-001 (send-time compaction). The 18 appended Stage 3 requirements have their own implementation and verification references.
- The audit split one ambiguous requirement (D-1) into recording and
  classification, and removed D-5 after evidence showed the observed stall was a
  provider issue rather than a code defect.
- The boundary between Stage 1 and downstream integration is documented: the
  downstream one-line `render_quality_summary` calls belong to the Stage 2/3/4
  owners because those paths are frozen for Stage 1.
- Stage 2 formalized 14 requirements (`REQ-INV-027`–`032`, `REQ-FR-033`–`037`,
  `ARCH-EA-004`, `REQ-SEC-002`, `REQ-COST-004`) from `Stage2_Requirements_v3.0.md`
  through baseline `b6d1c6b` (PR #31), keeping unimplemented items (adaptive
  early-stop, `research_state` JSON export, crash-resumable `exactly-once`,
  empirical cost benchmarking, and general NLI verification) explicitly marked
  deferred (`DEBT-011`–`DEBT-014`) and reconciling IDs against Stage 4/5 updates
  on `origin/master` (`6196d6c`).

### 4.2 Defect trends

| Defect | Detection | Class | Fix |
|---|---|---|---|
| Wrapper missed tool results stored in state | Supervisor review against the real node shape | Hidden dependency | Merge state + result histories with dedupe; regression test |
| WRAP-UP turn was not compacted | Supervisor review of `take_turn` | Coverage gap | Move compaction to function entry; regression test |
| CI `I001` masked by local ruff cache | GitHub CI | Environment/process | Import fix; use `ruff --no-cache` locally |
| Three macOS-only lock tests | Local baseline | Environment/test portability | DEBT-001; do not modify tests |

Stage 2 human review and negative testing across `pr1`–`pr9` resolved 21
discrete defects in follow-up `fix:` commits (`BUG-2026-11-09-S2-01` through
`BUG-2026-11-20-S2-08`):

| Defect (Stage 2) | Detection | Class | Fix |
|---|---|---|---|
| Malformed Stage 1 finding masked readable error (`dc45458`) | Review & negative test | Order-dependent precedence | Error-first scan independent of list order |
| Standalone `\r` bypassed duplicate heading check (`d51690e`) | Adversarial edge test | Input normalization | Normalize CRLF/CR to LF before section match |
| Future passages & dual-date sentences leaked (`be59d34`, `cf26688`) | Boundary tests | Lookahead / attribution | Coordinate-level masking; per-observation dates |
| Duplicates consumed budget & lost operators (`6d41418`, `96519db`, `987df65`) | Negative budget/unit tests | Deduplication ordering | Dedupe before budget; keep operators/units/permille |
| Split cross schema broke 8 Stage 3 replay tests (`625512a`) | Full offline regression | Cross-stage dependency | Single `_ClaimsEnvelope` with optional `responses` |
| Internal Manager schema entered shared `schemas.py` (`5092355`) | Cross-stage scope review | Architecture boundary | Isolate inside `research_support/manager_plan.py` |

### 4.3 Co-evolution of artifacts

Requirements, ADR, invariants, trace matrix, review memos, debt register, bug
diary, CI gates and the AI-use log were updated in the same sprint as the code.
The inherited AI-use entries identify opencode and
`cityu/CS5351/DeepSeek-V4-Flash`. The appended Stage 3 entry records an
OpenCode session using the same identifier for usage-record
review and cleanup. It does not establish authorship of earlier Stage 3
implementation work. Erroneous imported provider records remain removed
following the owner's attestation; the supplied Stage 1 transcript does not
establish Stage 3 tool or model usage.
The review memo records each verdict; the annotated D5 transcript marks
Stage 1 human interventions and their rationale.

For Stage 2, the 14 requirements (`docs/req/requirements.yaml`), ADR-004,
`INV-S2-1`–`6`, trace matrix, memory/permission/runtime-policy sections, nine
`docs/review-memo.md` entries (`RM-2026-11-09-S2-01`–`09`), `DEBT-011`–`014`,
eight bug-diary entries, and `docs/ai-use-log.yaml` (`AIU-2026-11-09-S2-001`–`016`
under `opencode` / `cityu/CS5351/DeepSeek-V4-Flash`) co-evolved with code across
`pr1`–`pr9` (`8b6a43a`..`b6d1c6b`) and were re-aligned against `origin/master`
(`6196d6c`).

### 4.4 What human oversight caught that the agent did not

- Three weak render-fidelity assertions that would have passed a stub.
- The result-first ledger bug that would have made D-1/D-2 blind in production.
- The missing WRAP-UP compaction that would have defeated half of the cost
  saving on the largest send.
- A cached-lint false green that only fresh CI exposed.
- Scope drift risks: the agent was stopped from expanding into frozen layers,
  and the downstream integration boundary was assigned to the owning stages.
- Stage 2 human oversight caught architectural, cross-stage, and test defects
  missed by happy-path checks: rejected placing internal
  `EnhancedResearchPlan` / `ManagerDisposition` in shared `agents/schemas.py`
  (`5092355`); caught a split cross-round schema breaking eight Stage 3 replay
  tests (`625512a`); caught standalone `\r` bypassing Manager duplicate-heading
  validation (`d51690e`); caught answered high-priority `unresolved` claims
  missing from the Manager disposition prompt (`9742d3f`); and caught an
  acceptance test passing a `list` instead of `records.append` to the fallback
  recorder.
- Stage 3: Reasoning and tool metadata could enter visible proposal text; duplicate JSON keys in ballots and contradictory actions embedded in lists bypassed simpler parsing. Hardened visible-text extraction; rejected duplicate ballot keys; extended proposal guards to inspect every explicit action, including list items.

## 5. Individual reflections

The deliverable requires a 300–500 word reflection per member, identified by
name and student ID. Stage 1 (`qiutian`), Stage 2 (`dengrui`), Stage 3 (Cun Zhuohong), and Stage 4
(`shizhongqi`) reflections are included below. The Stage 5 reflection
remains to be added before final submission.

### qiutian — Individual Reflection

**Name / Student ID: qiutian / 60249509**

I owned the Stage 1 analyst-layer guardrails end to end: the requirements
registry and traceability, the architecture decision for the additive state
channel (`ADR-002`), the deterministic checks (`D-1`–`D-4`, `ID-3`), the
envelope and renderer, the wrapper and persistence, the send-time compaction
path, the CI blocking gates, and the interface handoff to Stage 2.

Supervising `opencode` (`cityu/CS5351/DeepSeek-V4-Flash`) worked well when
turning a precise test contract into small, working increments. It handled the
mechanical parts of the work—pairing tool calls with results, producing
JSON-safe envelopes, building the render table, and running the offline
suite—quickly and with clear summaries. Keeping each batch small made every
review tractable.

The most important interventions were not code generation but review. I
rejected three render-fidelity tests that only substring-matched the summary
block because they would have passed against a stub, and required parsing the
markdown table and asserting each row's status and flags instead. I also caught
two real defects before merge: the wrapper initially read only the current
node's messages and would have missed tool results held in `state`, and
`take_turn` compacted only normal turns rather than the final `WRAP_UP` turn.
The result-first ledger defect was the most dangerous because it would have left
`D-1`/`D-2` silently blind in production while unit tests stayed green. Both
fixes started with a reproducing regression test. I also stopped the agent from
drifting into frozen platform layers and made the downstream integration
boundary explicit.

This experience reinforced that a green test suite is not the same as a correct
contract. The coding agent implements what tests assert, so weak assertions are
the main risk; tests must inspect real state shapes, table cells, and negative
cases. I also learned not to trust cached local tooling after CI exposed an
import-order error hidden by a cached `ruff` run, so we standardized on
`ruff check --no-cache .`. Next time, I would freeze the full public helper
interface (`get_quality`, `write_quality_summary`) and `D-4` evidence path
before the first implementation batch and run the semantic evaluation gate on a
real model earlier.

### shizhongqi — Individual Reflection

**Name / Student ID: shizhongqi / 60414267**

My Stage 4 work focused on turning the Portfolio Manager's textual decision
into a deterministic and auditable approval path. The most important design
decision was to separate the Stage 3 direction from the quantity calculation.
The Trader and risk discussion supplies a proposal and direction, while Stage
4 computes a Rule-based Reference quantity from an explicit account snapshot,
price, and baseline rule. This made the approved quantity reproducible and
allowed the system to report the binding portfolio constraint directly from
the calculation.

I also worked with the account and future-review boundaries. The simulated
account store checks snapshot identity and account version, and duplicate
requests replay idempotently. Future review distinguishes Actual, Reference,
and HOLD outcomes before sending a validated reflection to the existing memory
log. These boundaries helped keep deterministic policy decisions separate from
language-model output and from later market observations.

The Stage 5 interface review exposed a defect in the earlier fallback path.
Portfolio Manager used a local structured-to-free-text branch, but the branch
did not record the technical fallback. The correction adds one
record_fallback call with the required error category and preserves runtime
exception propagation. The focused tests verify that the fallback is recorded
once and that normal PM outputs remain compatible.

This work also changed how I assess AI-assisted development. A passing unit
test was insufficient when the cross-stage interface contract was incomplete.
The review required checking the actual call path, the ownership of the
fallback event, the AI-use log, and the distinction between business HOLD and
technical fallback. I learned to compare the implementation against the
interface document and the repository governance files before treating a
feature as delivered. In a future iteration I would freeze the Stage 3
handoff schema and the future-review record earlier, then make the AI-use
session, test evidence, and report paragraph part of the same review
checklist.

### dengrui — Individual Reflection

**Name / Student ID: dengrui / 60189508**

My Stage 2 responsibility was transforming the Bull/Bear research debate and
Research Manager from an unconstrained prompt exchange into a bounded,
auditable pipeline compatible with Stage 1, Stage 3, and Stage 5. The central
design lesson was drawing an unambiguous line between advisory language-model
proposals and authoritative deterministic code. Rather than trusting prompt
instructions to preserve evidence discipline, I enforced Stage 1 quality
precedence, coordinate-level future-passage masking, pre-invocation
`validate_research_state` checks, per-turn claim limits, conservative
deduplication, deterministic fact verification, and Research Manager disposition
and direction checks in code. Replacing raw cross-round debate history with
compact summaries and per-claim linked excerpts kept prompt context bounded
while retaining full audit trails inside `research_state`.

Supervising `opencode` (`cityu/CS5351/DeepSeek-V4-Flash`) across nine
incremental PR batches (`pr1`–`pr9`) showed both the value and real limits of
agent-assisted development. While `opencode` accelerated structured boilerplate
and refactoring, it regularly overlooked subtle boundary invariants that passing
happy-path tests hid: malformed Stage 1 findings masked readable errors
depending on list order, standalone carriage returns bypassed multiline
duplicate-heading checks, duplicate claims consumed new-claim budgets, and
normalization stripped comparison operators and units. Keeping every fix in a
separate `fix:` commit after writing a reproducing negative test turned review
findings into permanent guards instead of silent rewrites.

Cross-stage integration reviews taught me that module boundaries matter as much
as local logic. When the agent introduced a split cross-round schema that broke
eight Stage 3 replay tests and placed internal Manager models into shared
`agents/schemas.py`, rejecting both proposals forced cleaner isolation via a
single `_ClaimsEnvelope` and a private `research_support/manager_plan.py` module.
Reviewing generated tests also caught a false-negative acceptance bug where
passing a `list` instead of `records.append` silently disabled fallback checks,
while adding real provider SDK runtime-error and Stage 3 entrypoint acceptance
tests proved agent-written tests require the same scrutiny as production code.

In a future iteration, I would update the repository's formal Appendix M
registry, ADR-004, invariant register, and bug diary inside each feature PR
rather than consolidating governance documents afterward, and run the frozen
Stage 5 baseline manifest comparison early to measure Stage 2 cost trade-offs
empirically.

### Cun Zhuohong — Individual Reflection

**Name / Student ID: Cun Zhuohong / 60580313**

I was responsible for the Trader’s proposal, the risk discussion and optional vote, and the handoff to the Portfolio Manager. While reviewing the coding agent’s work, I saw the Trader write Sell in a Markdown bullet and Buy on the last line. The guard accepted Buy and the proposal reached `READY`. I hesitated over the bullet because our prompt asked the Trader to use lists. From the Portfolio Manager’s point of view, either line could reasonably be read as the instruction to follow.

I wanted two tests that differed by a single word. With Sell in the bullet and Buy on the last line, the guard had to reject the proposal. Changing the bullet to Buy should let the reply through with its original wording intact. Seeing those examples side by side made it easier for me to judge the agent’s fix. A rule that rejected every bulleted reply would pass the first test and fail the second. I also learned to look at how the Trader uses an action word. A Buy proposal still needs room to explain why someone might sell.

In a separate test, `SUI-USDC` was labelled as a stock and the simulated ledger showed a purchase of 27 shares. I kept the fix in the Stage 3 approval bridge. The regression test began with an entry already in the ledger, and we checked that the file stayed unchanged after rejection. If we had started with an empty ledger, a bug that cleared the file could have looked like a successful rejection. We also checked that valid symbols such as `BRK-B` and `0700.HK` still passed.

I approved 24 regression cases before either fix was implemented. Next time I would work through these examples with the Stage 4 owner while we define the handoff. For each rejected proposal, I would write down what the Portfolio Manager should receive and which earlier records should still be there. That would give us a shared basis for reviewing the first implementation.

## 6. AI use and transcripts

- `docs/ai-use-log.yaml`: shared records of agent, model, session, changed paths,
  verification and human review. Historical course records identify
  OpenCode/DeepSeek sessions, including the local repair and integration
  records.
- `docs/stage03/governance/ai-use-log.yaml`: Stage 3 module record. The erroneous
  imported provider records were removed on 2026-11-17 at the owner's
  attestation. One independently verified OpenCode/DeepSeek session is now
  recorded for usage-record cleanup only.
- The 18 November Stage 3 repair review records approval of 24 regression cases. Before implementation, 18 cases reproduced the defects and six controls passed. [Stage 3 review memo](docs/stage03/governance/review-memo.md) · [Shared AI-use log](docs/ai-use-log.yaml)
- `docs/code-governance/stage3-imported-records.json`: the erroneous imported
  provider evidence was cleared on 2026-11-17; no replacement is claimed.
- `transcripts/60249509-qiutian.md` and the raw
  `transcripts/ses_e5b6c3632ffek0gbuvm3op7JDQ.json`: the annotated OpenCode
  session identifying CityU DeepSeek for Stage 1. It does not cover Stage 3.
- The unchanged shared AI-use checker requires the designated OpenCode/DeepSeek
  identity. The 68 inherited master entries satisfy it. The verified Stage 3
  entry uses its actual personal-provider identifier, which does not satisfy
  the checker's fixed CityU identifier. That policy mismatch and the incomplete
  earlier Stage 3 session evidence remain outstanding.
- `AGENTS.md`, `Prompt.md`, `.opencode/rules.md`, `.agent/rules.md`: the
  coding-agent governance and launch prompt.
- Stage 2 AI-use disclosure and transcript: entries `AIU-2026-11-09-S2-001`
  through `AIU-2026-11-20-S2-016` in `docs/ai-use-log.yaml` (`opencode`,
  `cityu/CS5351/DeepSeek-V4-Flash`) and annotated intervention summary
  `transcripts/60189508-dengrui.md` covering `pr1`–`pr9` (`8b6a43a`..`b6d1c6b`).

## 7. Limitations and future work

- The semantic-evaluation gate blocks unapproved `prompts/` changes and requires a
  new EVA PASS plus a prompt-version bump; no prompt change was made in this
  iteration, so no model-based evaluation was required.
- The first-version audit does not cover analyst data-plane degradation (team
  decision, DEBT-004).
- Quality-file persistence uses the results directory; downstream prompt
  injection is owned by the consuming stages.
- The report length is well below the 10,000-word / 15-page target until the team
  adds member sections and reflections.
- Stage 2 deferred scope (`DEBT-011`–`DEBT-014`): empirical baseline-vs-Stage-2
  token/latency benchmarking (`REQ-COST-004`) and Bull/Bear order-swap
  robustness tests, adaptive convergence-based early stopping, global
  cross-round semantic deduplication, automatic persistence of `research_state`
  to final audit JSON, post-crash automatic checkpoint recovery with
  external-call `exactly-once` guarantees, general natural-language semantic
  fact checking, and a whole-run global deadline.

## Appendix A — Stage 1 requirement counts

| Type | Count |
|---|---:|
| Functional (`REQ-FR-*`) | 10 |
| Cost (`REQ-COST-*`) | 1 |
| Invariant (`REQ-INV-*`) | 8 |
| Architectural constraint (`ARCH-EA-*`) | 2 |
| Governance (`REQ-GOV-*`) | 3 |
| **Total** | **24** |

## Appendix B — Historical Stage 1 verification snapshot

- `ruff check --no-cache .`: pass
- `python -m pytest test/offline`: 1715 passed; 3 known macOS-only failures
- D7 gate scripts at that baseline: schema (24 requirements), exports, test
  approval, semantic gate, AI-use log and permissions passed locally.

These retained results describe the Stage 1 baseline. They do not establish
acceptance of the current integrated branch. Current run records and the
actual pull-request checks must be read separately, including the outstanding
course-session and source-owner review requirements described in section 6.
