# Architecture Blueprint

> This is the master constraint document for the system, read by the Plan agent and the team. The current revision focuses on Stage 1 (analyst-layer guardrails); other stages append their sections under the same structure. Do not invent undocumented content. Where this document and the code disagree, the code is authoritative and the discrepancy must be recorded in review.

## 1. Scope and Goals

- System: TradingAgents, a multi-agent financial analysis pipeline. Input `(ticker, trade_date)`; output a five-tier rating (Buy / Overweight / Hold / Underweight / Sell) plus the underlying reports.
- Course goal: deliver a verifiable, maintainable, auditable AI-enabled application with an AI coding agent under human supervision. This stage delivers the **analyst-layer guardrails**: deterministic quality checks, a quality contract, and context/cost governance.
- Non-goals: changing trading-decision logic; modifying downstream agent reasoning; online training or automated trading.

## 2. Architectural Drivers

1. **Verifiable**: program rules (not an LLM) produce machine-readable quality verdicts.
2. **Auditable**: every run is traceable (ledger, envelope, persisted files).
3. **Minimally invasive**: report text, graph topology, and exported interfaces stay unchanged.
4. **Cost-aware**: send-time context compaction reduces repeated tokens.
5. **Failure isolation**: data-plane degradation is made explicit; runtime exceptions are fail-closed and never disguised as success.

## 3. System Boundaries and Components

```
CLI / API entry
   └─ TradingAgentsGraph (orchestration)
        ├─ four analyst subgraphs (parallel)      <- Stage 1 quality-check point
        │    ├─ Market / Sentiment / News / Fundamentals
        │    └─ Guardrails side path: ledger -> checks -> Envelope -> state + disk
        ├─ Bull / Bear Researcher                 <- Stage 2
        ├─ Research Manager                       <- Stage 2
        ├─ Trader                                 <- Stage 3
        ├─ Risk debate (3 roles)                  <- Stage 3
        └─ Portfolio Manager                      <- Stage 4 (final decision)
Data layer: dataflows (router + vendors)          <- frozen for this stage
Model layer: llm_clients                          <- frozen; timeout implemented by Stage 5
Observability: CLI audit / Baseline               <- Stage 5
```

- Analyst layer: four reports + the optional `state["analyst_quality"]` key + `quality/*.json` artifacts.
- Downstream: Bull/Bear, Trader, and PM call `render_quality_summary(state)` when assembling their prompts (one line each, owned by each stage).
- Audit/Baseline: Stage 5; this stage does not modify its code.

## 4. Authority Boundaries (Advisory vs Authoritative)

- **Authoritative**: program-computed quality verdicts (status / findings / coverage / provenance), the deterministic verified snapshot, and ledger classification.
- **Advisory**: LLM report text itself; how downstream uses the quality verdicts is governed by each stage's prompt rules (a soft constraint).
- **Non-fabrication**: missing data must never be filled with defaults; exceptions must never be rewritten as normal results.

## 5. Coding-Agent Workflow

1. Read `AGENTS.md` and `Prompt.md`.
2. Produce an execution plan (traceability / interface / scope / testing / steps) and **stop for human approval**.
3. Tests first -> human approves tests -> implement -> verify (`ruff` + `pytest`) -> human review -> supervisor commits.
4. Each step is independently verifiable; the agent never runs unattended to completion.

## 6. Permissions and Governance

- File-level read/write rights are defined in `.opencode/permissions.jsonc` and `AGENTS.md` §4; the default is deny.
- Safety-path changes require an ADR, owner review, and human approval.
- `docs/ai-use-log.yaml` must be updated for AI-assisted code/prompt changes.

## 7. Verification Strategy

- Structural: `ruff check --no-cache .` and module-boundary review.
- Regression: `python -m pytest test/offline` with zero regression.
- Behavioural: `test/offline/test_guardrails_*.py` with seeded-fault positive cases and clean negative cases.
- Semantic: prompt changes go through the human semantic evaluation gate.
- CI: `.github/workflows/ci.yml` implements the six D7 blocking gates (test approval, static/contract/permission, requirements schema, semantic evaluation, regression, AI-use log) on pushes/PRs to `master`.

## 8. Observability

- Runtime: `state["analyst_quality"]` (in memory, checkpointed) and `quality/*.json` (on disk).
- Cost: `envelope.metrics` (best-effort); global token stats via the existing callback (Stage 5).
- Audit: Stage 5's `run_audit.json/.md`; this stage's data-plane degradations are outside its first-version coverage by team decision.

## 9. Change Policy

- Small, single-purpose commits, traceable to requirements.
- Changes that break the export surface or report text require an ADR and human approval.
- If docs and code disagree, code wins; record the discrepancy and fix the docs in the same sprint.
- Any cross-stage interface change must be agreed by both sides and reflected in both documents.

## 10. Stage 5 — Baseline, Run Audit and Reliability

### 10.1 Scope, goals and architectural drivers

Stage 5 adds three verifiable capabilities to the existing TradingAgents system: consistent technical-failure handling, CLI run audit, and comparable Baseline results for fixed cases. The existing Graph still receives the ticker, trade date and run configuration; its Agents perform investment analysis and decision-making. Stage 5 additionally produces Audit JSON/Markdown and offline CSV/Markdown summaries. It does not select stocks, adjust positions or reconsider the Portfolio Manager rating.

The design preserves the existing multi-Agent Graph, decisions, Prompts, tool results and AgentState contracts. Extensions are concentrated in the shared Structured Helper, LLM Factory, Data Router, CLI boundary and an independent read-only aggregator. No new business Agent, generic execution framework or live-trading interface is introduced.

The engineering goal is to express failure classification, recovery permission and technical fallback as deterministic testable rules, retain available audit facts even when execution fails, and align Baseline/Candidate inputs, configuration, outcomes and evaluation denominators.

| Architectural driver | System risk | Design response |
|---|---|---|
| Reliability | Structured Helpers may treat runtime timeouts as format failures and call free-text | Shared classification and exception propagation; separate compatibility fallback from runtime failure |
| Auditability | Run status, usage, failures and Decision Logs are scattered | CLI-owned AuditSession and JSON/Markdown from one fact source |
| Cost Control | Application retries may cause unbounded additional requests | Per-request timeout and a run-shared RecoveryBudget with zero additional calls by default |
| Safety | Failure or missing values may appear as valid decisions or healthy metrics | No fabricated default rating; unknown metrics remain unknown; observer failures are isolated |
| Reproducibility | Versions may use different cases, configuration, settlement and measurement rules | Six-case Manifest, read-only aggregation and case_id comparison |
| Integration | Stages share Graph, Helpers and Data Router | Preserve existing interfaces and state shapes; extend existing boundaries minimally |

The five local scope labels are BAS-001 (fixed cases, aggregation and comparison), AUD-001 (CLI audit), FR-001 (error classification), FR-002 (timeout and bounded retry), and FR-003 (actual technical path switches). These are architectural scope labels, not central requirement IDs. Independent requirements use the shared D1 registry and are linked through their source fields and the Trace Matrix.

### 10.2 ADD-based decomposition

The design starts from error propagation, experiment comparability, audit safety and cross-stage compatibility. It examines the existing Graph, Structured Helper, LLM Factory, Data Router, StatsCallbackHandler and Decision Log before assigning six responsibilities:

1. Shared error semantics: reliability.py owns categories, safe FailureInfo, recovery permission and the recorder port; classification makes no network request.
2. Model-call boundary: agents/structured.py preserves public interfaces, allows explicit format/capability compatibility, and propagates runtime timeout/auth/rate/network/unknown failures.
3. Timeout and budget: configuration/Factory own request timeout; run-shared RecoveryBudget permits extra calls only for verified idempotent reads.
4. Data-source switching: Router follows configured Vendors, records actual switches and constructs no data after exhaustion.
5. CLI audit: AuditSession collects run-boundary facts, atomically persists four outcomes and renders same-source Markdown, with independent completeness.
6. Offline evaluation: the aggregator reads Manifest/Audit/Decision Log and computes summaries/pairs without model, market or settlement execution.

Shared deterministic classification, bounded recovery and side-path observation reduce Stage-local semantic drift. Reusing Helpers and lifecycle boundaries introduces fewer modules than an event bus, Graph deadline framework or global fallback platform, and permits independent offline tests without changing business reasoning. The candidate comparison and trade-offs are recorded in the Stage 5 ADR and evaluation table.

### 10.3 Components, control and dependencies

```text
CLI ── AuditSession ── run_audit.json ── run_audit.md
 │          │
 │          └─ StatsCallbackHandler / FailureInfo / Fallback counters
 │
 └─ Existing TradingAgentsGraph
      ├─ Analysts / Researchers / Trader / Portfolio Manager
      │      └─ Structured Helper ── reliability.py
      │                              ├─ ErrorCategory / FailureInfo
      │                              └─ record_fallback / RecoveryBudget
      └─ Data Router ── configured Vendor chain

Offline: Manifest + Run Audit + Decision Log ── baseline.py ── Cases / Summary / Comparison
```

| Control | Owner | Boundary |
|---|---|---|
| Final investment rating | Existing Graph / Portfolio Manager | Stage 5 does not replace rating or approval rules |
| Error category and recovery eligibility | `reliability.py` | Classification makes no retry or fallback call |
| Structured-to-Free-text switch | Actual switching Helper or PM | Allowed compatibility cases only; one record |
| Data read and Vendor switch | Data Router | Configured Vendors only; remain within retry budget |
| Run outcome and Audit files | CLI / AuditSession | Observer failure cannot change business return or runtime exception |
| Experiment metrics and pairing | `baseline.py` | Reads existing execution and settlement evidence only |

RecoveryBudget, audit collectors and counters are run-scoped side contexts. They are not added to AgentState or Checkpoint. Existing `final_trade_decision`, `final_rating`, tool return types and main Graph order are preserved.

`reliability.py` does not import CLI, Graph, business Agents or concrete optional Provider SDKs. Structured Helpers and Data Router use its interfaces. CLI establishes the Audit Scope and associates existing callbacks; the Baseline aggregator reads disk inputs. Business Agents do not read Audit JSON and the aggregator does not invoke the Graph.

S1/S3 callers retain the public Structured Helper contract. S2 programmatic Hold is a business outcome, not technical fallback. If S4 Portfolio Manager retains a local `llm.invoke(prompt)` fallback branch, that branch records once immediately before the actual free-text call; Helper and PM must not count the same switch twice.

### 10.4 Runtime policies

| Trigger | Behavior | Audit observation |
|---|---|---|
| Explicitly unsupported Structured, None, or definite parse failure | Allow one Structured-to-Free-text switch | One STRUCTURED_UNSUPPORTED or SCHEMA_PARSE fallback |
| Timeout, authentication, rate limit, network, Provider-runtime or unknown failure | Propagate; do not enter text compatibility path | Failure category and failed CLI outcome; no fallback for that path |
| Retryable idempotent data-read failure | Apply existing Vendor/retry policy within the run budget | Actual additional calls and switches only |
| Unconfigured Vendor or exhausted configured chain | No outside Vendor and no invented market data | Preserve failure/no-data facts |
| Graph produces a valid five-tier rating | CLI success | Rating, calls, tokens, duration and artifacts |
| Explicit REVIEW | CLI review_required | Review semantics counted separately from technical failure |
| Escaping exception or no valid final decision | CLI failed | Safe failure summary |
| Caught external interruption | CLI interrupted | Separate terminal category |
| Audit persistence failure | Preserve original business result or exception | Independent incomplete audit_status when observable |

Technical fallback means an actual model-output-path or configured Vendor-path switch. S2 programmatic Hold, S1 missing data quality and S4 human review retain their own meanings.

### 10.5 Baseline experiment and evaluation boundaries

BAS-001 fixes six cases: AAPL, GOOGL and AMZN on 2024-03-15 and 2024-09-16. Analyst selection, discussion rounds, holding period, SPY Benchmark and run configuration are recorded. Baseline and Candidate require independent Decision Logs and equivalent initial state. Aggregation retains all terminal outcomes and reports observable calls/tokens/coverage, per-case duration and P50, ratings, settlement, Directional Coverage/Hit Rate and Mean Alpha.

Buy/Overweight is a hit when Alpha > 0; Sell/Underweight when Alpha < 0. Hold contributes to resolved-case Mean Alpha, but not the directional numerator or hit-rate denominator. The current native metric uses resolved cases as the Directional Coverage denominator. Pending, unscored and unknown values retain their distinct meanings.

The frozen Original TradingAgents + Passive Audit publication contains 6/6 successful cases, 119 logical LLM calls and 1,487,303 observed tokens. Independent offline settlement reports Directional Coverage 4/6, Directional Hit Rate 2/4 and Mean Alpha approximately +1.64%. These are Original baseline observations, not Candidate results. Candidate has not been run. The normalized Manifest, CSV and summary in `docs/experiments/stage5/baseline/` are the published sources; native logs remain Pending and derived settlement is separate.

### 10.6 Verification and architecture evolution

| Scope | Verification | Components |
|---|---|---|
| FR-001/002 | Positive/negative error classification, timeout propagation and retry-budget injection | Reliability, Structured Helper, Factory, Router |
| FR-003 | One free-text call/record for allowed switches; zero for forbidden runtime fallback | Helper, PM and Router |
| AUD-001 | Four outcomes, shared JSON/Markdown facts, redaction, atomic writes and observer isolation | CLI / AuditSession |
| BAS-001 | Six-case integrity, repeatability, missing metrics, Hold denominators and case_id pairing | Aggregator |

Deterministic offline tests precede real integration claims. A material policy or architectural change updates requirements, ADR, invariants and traceability together and verifies affected callers and existing regression tests.

### 10.7 Coding-agent workflow and responsibilities

Human owners establish requirements and constraints. The coding agent reads governance, interfaces, source and callers, then proposes files, tests and cross-module risks. Human-approved scope precedes implementation; safety-related tests require explicit approval. Self-reported success does not replace acceptance.

M1 establishes shared reliability and Structured/timeout boundaries; M2 integrates CLI audit and bounded Router recovery; M3 adds the read-only aggregator; M4 verifies integration and fixes blockers; M5 freezes Original evidence and prepares comparable evaluation. A final Candidate comparison remains unexecuted. Each stage reports behavior, tests, examples, limitations and reviewable changes.

The coding agent implements and tests within approved paths. Verification checks contracts, regression and risk. Human owners approve safety/cross-stage designs and decide final Git merge. Agents do not expand reliability scope or decide human acceptance of debt.

### 10.8 Permissions and safety governance

| Object | Stage 5 work | Constraint |
|---|---|---|
| `src/tradingagents/reliability.py` | Categories, FailureInfo, RecoveryBudget and recorder port | No business Agent, CLI or mandatory optional-SDK dependency |
| `src/tradingagents/agents/structured.py` | Propagation and compatibility fallback within existing signatures | Runtime failure cannot become normal text |
| `src/tradingagents/default_config.py`, `llm_clients/factory.py` | Per-request timeout validation and supported forwarding | No claim of a hard Graph Deadline |
| Data Router | Configured Vendor switching and bounded idempotent retries | Preserve tool results; no unconfigured Vendor |
| CLI audit boundary | Collect and persist run facts | Preserve business decisions and default Python API behavior |
| `src/tradingagents/baseline.py` | Offline reading, aggregation and pairing | No Graph, model or market-data request |
| Other stages and governance | Interface verification and approved documentation coordination | Separate approval; feature changes cannot rewrite their gates |

The path tables describe governance intent, not independently verified OS or native OpenCode enforcement. Actual tool permissions and checks must be verified. Audit uses a field whitelist and does not persist complete Prompts, Responses, secrets, raw exceptions or AgentState. Unknown failures retain safe summaries rather than sensitive context.

### 10.9 Observability and data ownership

Stage 5 records run-level facts rather than a complete call tree. Graph owns the rating and result; StatsCallbackHandler supplies observed logical calls and tokens; reliability supplies classified failures and actual switches; CLI records time, outcome and artifacts; Decision Log supplies the investment result and native settlement status.

`status` describes execution and `audit_status` describes audit completeness. Audit atomically writes running JSON and replaces it with terminal JSON; Markdown is rendered from the same object. Observer failures do not overwrite business success or swallow runtime errors. Forced process termination may leave only running JSON; no compensating daemon is introduced.

| Observation | Measurement boundary |
|---|---|
| LLM Calls | Logical callback-observed calls; not inferred SDK HTTP attempts |
| Tokens | Sum known usage with coverage; unknown is not zero |
| Failure / fallback | Classified technical failures and actual switches; Hold, absent analyst_quality and review are separate |
| Duration | Declared CLI wall-clock boundary; experiment comparisons use one common boundary |
| Rating / settlement | Graph rating and settled evaluation facts; native Pending and derived Resolved do not overwrite one another |

The Original experiment uses passive audit and separate settlement sidecars. Its extended normalized publication is not a native aggregator input: strict validation returned `ValueError: Invalid manifest fields`. Original unset parameters and native Pending logs remain unchanged. Comparison must align formulas and case IDs without inventing execution facts.

### 10.10 Change policy

Reliability changes begin with a requirement or reproducible failure and update the affected ADR, invariant, test and Trace Matrix. Shared Helper, CLI-terminal or Decision Log changes require caller-level verification; local fake-object success alone does not prove integration.

Verification has structural/permission, offline regression and behavioral tiers. Historical M1–M4 local checks and separately verifiable hosted checks are distinct evidence. Candidate execution, settlement and paired comparison remain subject to actual results. Unfinished integration is not labeled accepted.

Use small PRs, explicit file scope, test approval before implementation and independent review. Fix contract, safety, normal-path and gate blockers; record acceptable nonblocking limitations as debt. Shared permission or governance changes require human review independently of the functionality being checked.

## 11. Stage 2 — Bull/Bear Research and Research Manager

- **Scope (`research_enabled=True`, default `False`)**: Converts Stage 1 reports and `state["analyst_quality"]` into bounded, auditable Bull/Bear openings and cross rounds, culminating in a validated public three-section `investment_plan` for Stage 3. When `research_enabled=False`, baseline signatures, prompts, and legacy `max_debate_rounds` remain unchanged.
- **Components & Additive Wiring**:
  - `src/tradingagents/agents/researchers/{bull,bear}_researcher.py` (`create_bull_researcher`, `create_bear_researcher`): read-only quality consumption, snapshot build/reuse validation, independent openings, structured cross-round turns.
  - `src/tradingagents/agents/managers/research_manager.py` (`create_research_manager`, `_produce_plan`): deterministic evidence handoff, 2-call validation/repair budget, programmatic Hold, public `ResearchPlan` rendering.
  - `src/tradingagents/agents/research_support/`: `quality.py` (identity/error/partial classification), `research_state.py` (`shared_brief`, coordinate-level future-passage masking, `snapshot_id`, assignments, deterministic cross prompts), `claims.py` (`OpeningClaim`, `_ClaimsEnvelope`, single-call extraction, limits, conservative deduplication, citation counts), `fact_check.py` (conservative deterministic verification), `manager_plan.py` (private `EnhancedResearchPlan`, `ManagerDisposition`), `manager_validation.py` (references, high-priority dispositions, directional sources, rating↔action consistency).
  - **Additive wiring only (`ARCH-EA-004`)**: `src/tradingagents/agents/state.py` (`research_state: NotRequired[dict]`), `src/tradingagents/graph/conditional_logic.py` (bounded enhanced cross-round routing), `src/tradingagents/graph/trading_graph.py` (`RESEARCH_SCHEMA_VERSION` in checkpoint signature when enabled). Stage 1 `guardrails/**`, Stage 3 `stage3_*`/`trader`/`risk_mgmt`, shared `agents/schemas.py`, and Stage 5 `cli`/`reliability` remain untouched by Stage 2.
- **Authority Boundaries (Advisory vs Authoritative)**:
  - **Advisory**: Bull/Bear structured claims and responses, and Research Manager proposed ratings/rationales/dispositions.
  - **Authoritative**: Deterministic Stage 1 quality precedence (`excluded` / `unverified` / `supporting` / `evidence`), coordinate-level future-date masking, `validate_research_state` pre-LLM check, per-turn claim limits & conservative deduplication, deterministic fact verifier, Manager disposition/reference/direction validator, and programmatic Hold after repeated content failure.
  - **Fail-closed runtime boundary**: Provider runtime exceptions propagate unchanged to Stage 5 (`REQ-INV-031`); Stage 5 `record_fallback` is invoked strictly for eligible structured-output technical incompatibility (programmatic Hold is a business policy outcome per `P-S5` boundary, not technical fallback).
- **Verification, Observability & Change Policy**:
  - Verification at `b6d1c6b`: `ruff check --no-cache .`, focused Stage 2 suite (`test/offline/test_research_*.py`, `test/offline/test_stage2_*.py` — 392 passed), and full offline suite (2,951 passed).
  - Observability: `research_state` tracks `claim_records` (`accepted`/`rejected`/`duplicates`/`original_reply`), `assignment_responses`, `pending_claims`, and citation counts in memory (deferred JSON export tracked in `DEBT-012`), alongside Stage 5 `record_fallback`.
  - Change policy: Altering Stage 2 invariants, shared wiring hooks, or Stage 1/3/5 interfaces requires updating ADR-004, `requirements.yaml`, and human review.
