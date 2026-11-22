# AGENTS.md — Coding Agent Entry Point (CS5351 Team Project)

> This file is the single entry point for the coding agent (opencode). At the start of every session, read this file, then follow the reading order in §2. Do not write code before reading the documents and receiving human approval.

## 1. Project and Build Target

- Project: TradingAgents (multi-agent financial analysis pipeline; `src/` layout).
- Course: CS5351 Agentic Software Engineering Project.
- Current scope: **Stage 3 Trader and risk integration** with the existing analyst, research, portfolio and audit modules.
- Mainline branch `master`; personal development branch `dev/zhuohongcun`. Pull requests into `master` require CI to pass.

## 2. Reading Order

1. `docs/req/requirements.yaml` + `docs/req/req-schema.json` — requirements registry and format constraints;
2. `docs/architecture/adr/` — architecture decisions (relevant: `002-analyst-guardrails.md`);
3. `architecture-blueprint.md` (repository root) — system boundaries and components (if it conflicts with code, code wins; never invent content);
4. `docs/architecture/invariants.md`, `runtime-policy-catalog.md`, `memory-design.md`, `trace-matrix.md`;
5. `docs/code-governance/structural-constraints.md`, `verification-constraints.md`;
6. `Prompt.md` — the launch instruction for this session.

## 3. Code Baseline and Environment

- Code baseline: the supplied `master` snapshot `d39d56f`. Where documentation and code disagree, **the code is authoritative**. Record the discrepancy in the delivery note.
- Python: CI uses 3.13. Stage 3 also supports local development with Python 3.14. Use an isolated environment and install the declared development dependencies with `python -m pip install -e ".[dev]"`.
- Offline tests run with `python -m pytest test/offline` (no API keys). `test/live/` requires real credentials and is not run by default.

## 4. Original Stage 1 Path Constraints

**Writable (the only allowed area for this stage)**

- `src/tradingagents/guardrails/**` (new package);
- `src/tradingagents/agents/analysts/**` (only the four analyst files and `turn.py`; existing exports must be preserved);
- `test/offline/test_guardrails_*.py` (new tests).

**Additive wiring only (must match ADR-002 exactly; do not expand)**

- `src/tradingagents/agents/state.py`: add the `analyst_quality` field and its private merge reducer;
- `src/tradingagents/graph/setup.py`: add the `"analyst_quality": dict` key to the `_analyst_graph()` output whitelist.

**Frozen (do not modify; if a change is required, stop and report to the supervisor)**

- `src/tradingagents/dataflows/**` (including `router.py`, `vendors/**`);
- `src/tradingagents/llm_clients/**`;
- `src/tradingagents/agents/tools.py` and `agents/structured.py`;
- `src/tradingagents/agents/researchers/**`, `agents/trader/**`, `agents/managers/**`, `agents/risk_mgmt/**`;
- `src/cli/**`, `src/main.py`, `default_config.py`, `pyproject.toml`;
- `.github/**`, `prompts/**` (prompt version files are maintained by humans), `docs/**` (human-maintained), `AGENTS.md`, `Prompt.md`;
- Any path not listed as writable above.

## 5. Original Stage 1 Module Organization

```
src/tradingagents/guardrails/
├── __init__.py      # Public API: render_quality_summary / get_quality / write_quality_summary /
│                    #             guard_analyst / record_prefetch / reset
├── config.py        # GUARDRAILS_* environment configuration (do not modify default_config.py)
├── ledger.py        # Tool-call trace parsing, outcome classification, thread-safe prefetch staging
├── envelope.py      # AnalystReportEnvelope (pydantic) + status verdict + to_dict()
├── evidence.py      # Snapshot/news evidence parsing + currency resolution
├── context.py       # compact_for_send(): send-time compaction (REQ-COST-001)
├── wrap.py          # guard_analyst(): terminal-round grading (does not catch inner exceptions; fail-closed)
├── checks/
│   ├── __init__.py  # run_checks(...) -> Finding[]
│   ├── degradation.py   # REQ-FR-002 .. REQ-FR-004 (D-1 classification lives in ledger.py)
│   └── currency.py      # REQ-FR-005
├── render.py        # render_quality_summary() / write_quality_summary()
└── policy.py        # severity -> disposition (annotate only in this version)
```

Import direction: `guardrails` may depend only on the standard library and `tradingagents.dataflows.*`. It must **not** import `graph/`, `agents/state.py`, or other agent modules. `turn.py` and the four analyst files may depend on `guardrails` (one-way; no cycles).

## 6. Integration Contracts (Must Not Break)

1. **Report text unchanged**: the contents of `state["market_report"]`, `state["sentiment_report"]`, `state["news_report"]`, `state["fundamentals_report"]` remain byte-identical.
2. **Exports preserved**: `market/news/fundamentals_analyst.TOOLS`, `turn.WRAP_UP`, `create_*_analyst(llm)`, and `take_turn(prompt, llm, tools, messages)` keep their names, types, and signatures.
3. **`analyst_quality`**: an optional state key whose value is `{analyst: envelope}` with keys `market / sentiment / news / fundamentals` (graph-config key `social` maps to `sentiment`). Parallel writes are merged by the state reducer.
4. **Downstream consumption**: `render_quality_summary(state)` returns either `""` or a summary block of at most 300 tokens. Downstream must not interpret an absent block as healthy.
5. **Fail-closed**: analyst runtime exceptions propagate unchanged; this layer does not produce degraded reports or absorb exceptions.
6. **Data-plane degradation**: router sentinel strings (`NO_DATA_AVAILABLE:` / `DATA_UNAVAILABLE:`) and sentiment placeholders (`<stocktwits unavailable:` / `<Reddit unavailable:`) are inputs to REQ-FR-001..003 and must not be swallowed or rewritten.

## 7. Verification Requirements (Every Round)

1. `ruff check --no-cache .` reports no errors (no-cache matches CI);
2. `python -m pytest test/offline` passes with **zero regression** against existing tests;
3. Each new requirement has tests in `test/offline/test_guardrails_*.py`, and the tests are **submitted and approved before implementation** (course Test Approval Gate);
4. Every requirement/invariant has a test mapping in `docs/architecture/trace-matrix.md`;
5. Prompt changes are semantic changes and must go through the semantic evaluation gate (human); they must not be mixed into a code commit.

## 8. Change and Commit Workflow

- Complete one small feature at a time; run verification; report files, test results, and deviations; **the supervisor (human) reviews and commits**. The coding agent must never run `git commit`, `git push`, force-push, or create a PR.
- Commit messages follow `feat|test|fix|docs|refactor: <scope> <summary>`. Do not add `Co-Authored-By` or any extra attribution trailer.
- Every AI-assisted change to `src/**`, `test/**`, `prompts/**`, requirements (`docs/req/**`), or architecture documents (`docs/architecture/**`) requires a matching update to `docs/ai-use-log.yaml` (record `agent: "opencode"`, model, session, changed paths, verification, human review).
- The supervisor commits to local `dev/zhuohongcun` and pushes to `origin/dev/zhuohongcun` after review.

## 9. Prohibitions

1. Do not modify frozen paths; if a change is unavoidable, stop and explain why (course rule: safety-path changes require an architecture decision and human approval).
2. Do not add third-party dependencies (pydantic and the rest are already declared).
3. Do not run tests against the network; do not write API keys, tokens, or credentials into code, logs, or the AI-use log.
4. Do not rewrite or delete existing tests to make new code pass.
5. Do not invent missing documentation; report documentation gaps to the supervisor.
6. Do not start writing code before an approved execution plan (see `Prompt.md`).

## Stage 3 integration scope

The Stage 1 writable and frozen lists above describe its original module work. Stage 3 extends the same baseline through the files listed in docs/stage03/governance/file-manifest.json. The module requirements also appear in the central requirement registry and trace matrix.

The active Stage 3 boundary is the existing research plan, guarded Trader proposal, ordered risk discussion and optional final vote. Stage 4 retains quantity calculation, account and price inputs, business review and optional local account application. The graph approval entry supplies saved Stage 3 configuration and requires the validated completed receipt.

Source owners review shared changes to graph, account, approval, audit and reliability code. The declared contribution does not grant blanket access to other files or establish a completed source-owner review. Preserve existing exports, checkpoints and upstream report text.

## Stage 5 — Baseline, Run Audit and Reliability Constraints

### Build target and applicability

Stage 5 extends existing TradingAgents with deterministic classification/bounded recovery (FR-001/002/003), CLI audit (AUD-001) and six-case aggregation/comparison (BAS-001). Existing Graph/Agents retain investment decisions. Audit and Baseline observe, record and evaluate without changing ratings.

This section applies to Stage 5 tasks only. Original Stage 1 guardrails permissions/additive wiring and the existing Stage 3 integration rules remain stage-specific. Historical Stage 5 changes do not authorize future writes; each task names its exact approved files.

### Read before edit

1. Read central Stage 5 requirements and related invariants; identify the behaviors behind BAS-001, AUD-001 and FR-001/002/003.
2. Read Blueprint Stage 5, ADR-006 and `docs/architecture/{invariants,trace-matrix,runtime-policy-catalog,memory-design,permission-model,evaluation-table}.md`.
3. Read Structural/Verification Constraints, MCP Tool Manifest, both rule files and JSONC permissions.
4. Check current master, working branch, actual source, callers and tests. Old plans are not source facts.
5. Read Prompt.md. Propose scope, interfaces, tests and cross-stage effects before implementation; obtain actual human approval for plan/tests.

CI uses Python 3.13; local versions must be reported accurately. Use `ruff check --no-cache .` and `python -m pytest test/offline`. Live tests/paid experiments need separate human authorization. This documentation-alignment task changes no runtime behavior and grants no new feature implementation.

### Module responsibilities

| Component | Path | Stage 5 responsibility |
|---|---|---|
| Shared reliability | `src/tradingagents/reliability.py` | ErrorCategory, safe FailureInfo, RecoveryBudget, record_fallback |
| Structured Helpers | `src/tradingagents/agents/structured.py` | Separate compatibility failure from runtime failure; preserve signatures |
| Configuration/Factory | `src/tradingagents/default_config.py`, `src/tradingagents/llm_clients/factory.py` | Validate/forward per-request timeout to supported clients |
| Router/Vendors | `src/tradingagents/dataflows/router.py`, Yahoo common, Reddit | Bounded idempotent reads, configured switches, retry ownership |
| CLI audit | `src/cli/audit.py`, run/main/stats_handler | Lifecycle, four outcomes, safe observable metrics and artifacts |
| Baseline | `src/tradingagents/baseline.py`, example Manifest | Read-only aggregation, pairing and synthetic example |
| Tests | Approved M1/M2/Baseline and affected CLI/Router/Agent tests | Positive/negative requirements and compatibility regression |

Shared Helper, Factory, Router, CLI and existing-test work lists affected functions/callers and regression evidence. Stage 5 does not modify State, Graph topology/routing, Agent Prompts, S1–S4 business logic, trading approval or result fields without separate cross-stage approval.

### Integration contracts

1. Preserve AgentState, Graph order, `final_trade_decision`, `final_rating`, factory signatures and tool returns. Add no Stage 5 State channel.
2. Only explicitly unsupported Structured, None and definite Schema/parse failures permit free-text. Runtime timeout/auth/rate/network/Provider/unknown errors propagate; do not fabricate Hold/BUY/SELL/success.
3. `llm_timeout_seconds` controls one request. Extra application retries default to zero and require shared RecoveryBudget permission for idempotent Router reads. Do not infer SDK attempts.
4. Actual switching boundaries own technical fallback; business Hold/REVIEW or approval reduction is not fallback. S4 owns PM-local wiring/tests.
5. CLI outcomes are success, review_required, failed, interrupted; audit_status is independent. Observer failure preserves the original business result/exception. Exclude complete Prompts, Responses, secrets, raw exceptions and personal absolute paths.
6. Baseline is read-only, pairs case_id values and retains failed/Pending/unknown facts and correct Hold denominators. Keep Baseline, Candidate and derived settlement sources separate.
7. Stage 5 adds no checkpoint-recovery/cross-process resume feature; do not claim one in tests or delivery.

### ADD, approval and delivery

Identify requirements, scenarios, drivers, acceptance metrics and existing reusable mechanisms. Compare only necessary tactics; define responsibilities/interfaces without a generic recovery platform or event bus. Propose independently verifiable steps with exact files, tests, negative cases and risks, then obtain human approval. Implement approved tests/behavior in small steps and retain actual failures/skips.

Review prioritizes P0/P1, contracts, safety, normal-path failures and required gates. Record nonblocking limits without endless review expansion. Report changes, mapping, evidence, risks and next steps; the human decides acceptance and merge. Explicit user authorization for a documentation task does not establish historical human approvals.

### Verification and change policy

- Every requirement has a test mapping; each invariant has a violation-catching negative. Offline tests use fakes, no network, secrets or real accounts.
- Run targeted tests, applicable full offline regression and static checks. Do not delete/weaken tests or change gate checkers to hide failure.
- Update affected D1/D2 ownership/permission/test mapping and actual AI-use evidence together. Preserve the existing Stage 1–4 text and historical records.
- Ordinary features cannot modify shared governance, workflows or checkers. This task authorizes only its listed documentation/ID integration; safety permission policy remains subject to human review.
- Record real Agent/model/session information. If the fixed AI-use checker rejects actual tool identity, report the conflict instead of inventing a compliant identity or rewriting the checker.
- Local checks do not establish GitHub Actions or Branch Protection success. Frozen Original data is not a Candidate result, and unobserved Provider/SDK behavior is not verified evidence.

## Stage 2 — Bull/Bear Research and Research Manager Constraints

- **Writable (Stage 2 scope)**:
  - `src/tradingagents/agents/researchers/**` (`bull_researcher.py`, `bear_researcher.py`)
  - `src/tradingagents/agents/managers/research_manager.py`
  - `src/tradingagents/agents/research_support/**` (`quality.py`, `research_state.py`, `claims.py`, `fact_check.py`, `manager_plan.py`, `manager_validation.py`)
  - `test/offline/test_research_*.py`, `test/offline/test_stage2_*.py`
- **Additive wiring only (ADR-004 / `ARCH-EA-004`; human review required)**:
  - `src/tradingagents/agents/state.py` (`research_state: NotRequired[dict]`)
  - `src/tradingagents/graph/conditional_logic.py` (bounded enhanced cross-round routing when `research_enabled=True`)
  - `src/tradingagents/graph/trading_graph.py` (`RESEARCH_SCHEMA_VERSION` in checkpoint signature when `research_enabled=True`)
- **Frozen for Stage 2**: `src/tradingagents/guardrails/**`, `agents/analysts/**`, `agents/trader/**`, `agents/risk_mgmt/**`, `agents/stage3_*`, `agents/schemas.py` (keep `EnhancedResearchPlan` private in `research_support/manager_plan.py`), `portfolio_review/**`, `agents/managers/portfolio_manager.py`, `dataflows/**`, `llm_clients/**`, `cli/**`, `reliability.py`, `baseline.py`.
- **Integration contracts**:
  - `research_enabled` defaults to `False` and preserves baseline signatures and legacy `max_debate_rounds` behavior (`REQ-INV-032`).
  - `analyst_quality` and the four analyst reports are read-only (`REQ-INV-027`); `investment_plan` remains a strict three-section public string (`Recommendation`, `Rationale`, `Strategic Actions`) (`REQ-INV-030`).
  - Provider runtime exceptions propagate fail-closed (never converted to Hold or free-text fallback); Stage 5 `record_fallback` logs eligible technical switches only (`REQ-INV-031`).
- **Focused verification commands**:
  - `ruff check --no-cache .`
  - `GUARDRAILS_PERSIST=false python -B -m pytest -q -p no:cacheprovider test/offline/test_research_*.py test/offline/test_stage2_*.py`
  - `GUARDRAILS_PERSIST=false python -B -m pytest -q -p no:cacheprovider test/offline`
