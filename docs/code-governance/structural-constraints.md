# Structural Constraints

> Rule: each architectural element maps to **exactly one module**; new work **extends the existing baseline, never replaces it**; every module and function references the architecture decision and invariant it implements; authority boundaries are explicit.

## 1. Module Mapping (Architectural Element -> Module)

| Architectural element | Module | Notes |
|---|---|---|
| Graph orchestration / analyst subgraph construction | `src/tradingagents/graph/` (`setup.py`, `analyst_execution.py`, `trading_graph.py`, `conditional_logic.py`, `propagation.py`) | Existing; only the one-key whitelist edit in `setup.py` is allowed (ADR-002) |
| Analyst nodes | `src/tradingagents/agents/analysts/` (market / sentiment / news / fundamentals / turn) | Writable in this stage; exports must be preserved |
| **Analyst quality guardrails (new)** | `src/tradingagents/guardrails/` | New in this stage; all checks, ledger, envelope, rendering, and compaction live here |
| Shared state schema | `src/tradingagents/agents/state.py` | Only the additive `analyst_quality` field and its private reducer are allowed |
| Data access | `src/tradingagents/dataflows/` (`router.py`, `vendors/**`) | **Frozen** for this stage |
| LLM clients | `src/tradingagents/llm_clients/` | **Frozen** (timeout implemented by Stage 5) |
| Downstream research/trading/risk/portfolio | `src/tradingagents/agents/{researchers,trader,managers,risk_mgmt}/` | **Frozen**; each stage integrates the quality summary itself (one line) |
| CLI | `src/cli/` | **Frozen** (audit implemented by Stage 5) |
| Offline tests | `test/offline/test_guardrails_*.py` | New in this stage; existing tests must not be modified |
| Docs and governance | `docs/`, `AGENTS.md`, `Prompt.md`, `.opencode/`, `.agent/` | Human-maintained; the coding agent is read-only |

## 2. Internal Structure of the New Module (Stage 1 only)

```
guardrails/
├── __init__.py, config.py, ledger.py, envelope.py, evidence.py,
├── context.py, wrap.py, render.py, policy.py
└── checks/{__init__.py, degradation.py, currency.py}
```

- Each file has one responsibility (ledger / contract / evidence / compaction / wrapping / rendering / policy / checks);
- Checkers live under `checks/`; a new rule extends the existing `run_checks` registry rather than creating a parallel subsystem;
- Every new behaviour has a requirement entry in `docs/req/requirements.yaml` and a test mapping in `trace-matrix.md`.

## 3. Dependency Direction

```
agents/analysts/**  ->  guardrails/**  ->  stdlib + dataflows/** (read-only calls)
graph/**            ->  agents/** (existing)
```

- `guardrails` must not import `graph/`, `agents/state.py`, or other agent modules;
- No reverse dependency (`dataflows` must not import `guardrails`);
- No new third-party dependencies.

## 4. Permission Boundaries

- Stage 1 owns only: `guardrails/**`, `agents/analysts/**`, `test/offline/test_guardrails_*.py`, plus the two additive wiring edits defined in ADR-002;
- Any other module change requires: (1) an ADR; (2) review by its owner; (3) human approval. The coding agent must not expand scope on its own.

## 5. Enforcement

- Structural constraints are enforced by `ruff check .` (imports/style), code review (module boundaries), and zero regression in existing tests;
- On violation, follow `AGENTS.md` §9: stop, report, and let the supervisor decide.

## Stage 3 integration mapping

The Stage 3 contribution extends the original stage-specific mapping. Source-owner review remains required for shared files.

| Architectural element | Module | Boundary |
| --- | --- | --- |
| Trader and ordered risk validation | agents/stage3_guard.py | Checks committed input, action and discussion integrity |
| Effective evidence quality | agents/stage3_quality.py | Reads producer reports and metadata without rewriting them |
| Visible reply text | agents/stage3_text.py | Extracts supported visible content before commitment |
| Optional ballot collection and tally | agents/stage3_voting.py | Model ballots, deterministic finalization and guarded handoff |
| Preserved receiving record | agents/stage3_portfolio.py | Revalidates the original boundary after manager judgment |
| Bound numerical approval | agents/stage3_approval.py | Explicit account, quote, rules, limits and current review |
| Stage 4 receiving and account application | portfolio_review/handoff.py, pipeline.py, account.py | Adapts the validated receipt before optional local persistence |
| Future outcome review | portfolio_review/review.py, memory.py | Distinguishes zero fill, reference and actual fill outcomes |

Paths in this table are below src/tradingagents. The integrated pipeline imports the approval bridge locally to avoid a package-initialization cycle. No new top-level state channel is introduced.

## Stage 5 — Structural Constraints

### Module mapping

Each added element has one primary owner. Shared interfaces are reused instead of copying classification, recovery or audit logic.

| Architectural element | Primary module | Boundary |
|---|---|---|
| Error semantics, retry budget, fallback port | `src/tradingagents/reliability.py` | Shared semantics; no CLI/Graph import or requests |
| Structured propagation/compatibility | `src/tradingagents/agents/structured.py` | Existing signatures; compatibility errors only |
| Timeout configuration | `src/tradingagents/default_config.py` | Type/range validation; preserve SDK retry meaning |
| Timeout forwarding | `src/tradingagents/llm_clients/factory.py` | Supported clients; no Graph Deadline |
| Vendor order/application retry | `src/tradingagents/dataflows/router.py` | Shared RecoveryBudget; preserve sentinels/returns |
| Internal retry ownership | `src/tradingagents/dataflows/vendors/yahoo/common.py`, `src/tradingagents/dataflows/vendors/reddit.py` | Avoid stacked or unpermitted retries |
| Safe run persistence | `src/cli/audit.py` | AuditSession, whitelist, atomic JSON; no investment policy |
| Lifecycle and command wiring | `src/cli/run.py`, `src/cli/main.py` | Existing run entry and Baseline commands |
| Observable LLM statistics | `src/cli/stats_handler.py` | Logical calls, known tokens/coverage; no guessed SDK attempts |
| Offline aggregation/comparison | `src/tradingagents/baseline.py` | Stored Manifest/Audit/log only; no execution/prices/settlement |
| Synthetic input | `examples/baseline_manifest.json` | Example only, not actual six-case evidence |

### Dependencies and authority

```text
CLI run/main -> AuditSession -> observed run facts
             -> existing TradingAgentsGraph
             -> Baseline aggregator (offline command)
StatsCallbackHandler -> observable metrics -> AuditSession
Structured Helper / Router -> reliability.py
Factory -> configuration
Vendor retry boundaries -> approved recovery interface
Aggregator -> stored Manifest / Audit / Decision Log (read-only)
```

- Reliability has no reverse dependency on Graph, CLI, State, market SDKs or a Provider. Classification never initiates recovery.
- Helper, Router and CLI own call-boundary execution policy; the classifier hides no second framework.
- Graph/business Agents own investment conclusions. CLI classifies runs without default ratings. Aggregation evaluates evidence without updating native logs.
- Side contexts are run-scoped, outside State/Checkpoint. Stage 5 adds no cross-process checkpoint recovery.

### Extension rules and verification

Preserve signatures, outputs, Graph topology and existing tool types. Define categories/fallback behavior once. PM-owned switches use the shared port at their actual boundary. Link new responsibilities to requirements, ADR-006 and invariants through module/interface documentation, tests and Trace Matrix; mechanical line-by-line labels are unnecessary.

Extend existing Helper/Router/Factory/Stats/CLI boundaries minimally. Do not add event buses, cross-model switching, generic recovery orchestration or dependencies. File writes are task-scoped, including shared modules and old tests; business-Agent changes remain owner-controlled. Audit excludes secrets, raw Prompt/Response/exception content and private absolute paths. UNKNOWN does not automatically recover.

Review dependencies, signatures, approved paths, permissions and AI-use. Behavioral tests cover four outcomes, propagation, unique switching, concurrent budgets and Baseline denominators; run existing offline regression. Restore any violated Graph/interface boundary before accepting the change. Current documentation alignment changes no implementation module.

## Stage 2 — Structural Constraints

### Module mapping

Stage 2 extends the shared baseline per ADR-004 (`ARCH-EA-004`) while preserving all Stage 1, Stage 3, Stage 4, and Stage 5 ownership boundaries.

| Architectural element | Module (`src/tradingagents/...`) | Boundary |
| --- | --- | --- |
| Bull / Bear researcher nodes | `agents/researchers/bull_researcher.py`, `bear_researcher.py` | Preserve `(llm, memory)` factory contracts; validate reused `research_state` prior to LLM calls |
| Research Manager & public 3-section renderer | `agents/managers/research_manager.py` | Bounded 2-call budget, CR-safe section checks, programmatic Hold, fail-closed runtime exceptions |
| Stage 1 quality & identity evaluator | `agents/research_support/quality.py` | Read-only evaluation (`excluded`/`unverified`/`supporting`/`evidence`); error precedence over malformed findings |
| Shared brief, lookahead filter, state & cross prompt | `agents/research_support/research_state.py` | Coordinate-level future passage masking, SHA-256 `snapshot_id`, frozen assignments, linked-excerpt prompts |
| Structured claim extraction, limits & dedup | `agents/research_support/claims.py` | Single `_ClaimsEnvelope` (preserving Stage 3 replay schema identity), limits (`3`/`600`), conservative dedup, citation counts |
| Conservative deterministic fact verifier | `agents/research_support/fact_check.py` | Per-observation date binding, units, negation, and residual factual checks without extra LLM calls |
| Private Manager plan & validation | `agents/research_support/manager_plan.py`, `manager_validation.py` | Keep `EnhancedResearchPlan` / `ManagerDisposition` out of shared `agents/schemas.py`; enforce dispositions, refs & direction |
| Additive state & graph wiring | `agents/state.py`, `graph/conditional_logic.py`, `graph/trading_graph.py` | Optional `research_state`, bounded enhanced cross-round routing, `RESEARCH_SCHEMA_VERSION` checkpoint signature |

### Dependencies and boundary rules

- Internal Stage 2 schemas must never expand shared `agents/schemas.py`.
- Stage 2 modules never mutate `analyst_quality`, never redefine Stage 1's reducer/whitelist, and never import or emit Stage 3 `stage3_control`/`stage3_vote` internals.
- Stage 2 calls Stage 5 `record_fallback` solely at technical structured-compatibility switches, never for content repairs or programmatic Hold.
