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
