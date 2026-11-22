# Permission Model

> Rule: **default deny (no read, no write)**; every path is explicitly whitelisted. Permissions are defined per AI coding-agent role and are consistent with `AGENTS.md` §4 and `.opencode/permissions.jsonc`.

## 1. Roles

| Role | Description | Default permission |
|---|---|---|
| **Supervisor (human)** | Approves plans, reviews changes, commits/pushes | Full authority (never bypasses ADR/review) |
| **Planner (AI)** | Reads docs and produces the execution plan | Read-only; **no writes** |
| **Builder (AI)** | Implements code and tests per the approved plan | Write only in whitelisted paths |
| **Verifier (AI/CI)** | Runs lint/tests and reports results | Read-only; no business-file writes |

## 2. File-Level Whitelist (Stage 1)

| Path | Planner | Builder | Verifier | Supervisor |
|---|---|---|---|---|
| `src/tradingagents/guardrails/**` | R | **W** | R | R/W |
| `src/tradingagents/agents/analysts/**` | R | **W** | R | R/W |
| `test/offline/test_guardrails_*.py` | R | **W** | R | R/W |
| `src/tradingagents/agents/state.py` | R | **W (ADR-002 additive edit only; human review required)** | R | R/W |
| `src/tradingagents/graph/setup.py` | R | **W (ADR-002 additive edit only; human review required)** | R | R/W |
| `src/tradingagents/dataflows/**` | R | — | R | R/W (ADR + owner review) |
| `src/tradingagents/llm_clients/**` | R | — | R | R/W (ADR + owner review) |
| `src/tradingagents/agents/tools.py` | R | — | R | R/W (ADR + owner review) |
| `src/tradingagents/agents/structured.py` | R | — | R | R/W (ADR + owner review) |
| `src/tradingagents/agents/{researchers,trader,managers,risk_mgmt}/**` | R | — | R | R/W (each owner) |
| `src/cli/**`, `default_config.py`, `pyproject.toml` | R | — | R | R/W (ADR required) |
| `docs/**`, `AGENTS.md`, `Prompt.md`, `.opencode/**`, `.agent/**`, `prompts/**`, `.github/**` | R | — | R | R/W (supervisor-maintained) |
| Any unlisted path | — | — | — | Explicit approval required |

Legend: R = read; W = write; — = no permission.

## 3. Enforcement and Boundaries

- **Permission (who may call)** and **Hook (when or under which precondition)** are complementary: this model defines who may write which paths; test-first, ADR approval, and the AI-use log are process hooks enforced by `Prompt.md` and human gates.
- The Builder must not modify paths outside the whitelist within a session; if a change is unavoidable, stop and report to the Supervisor.
- Permission changes (new writable paths, relaxed frozen paths) require updating this file and `.opencode/permissions.jsonc`, and must be recorded in an ADR.
- On violation: the Supervisor stops the session, rolls back the out-of-scope change, and records it in `docs/bug-diary.md`.

## Stage 5 — File Permissions for Baseline, Audit and Reliability

This section describes historical Stage 5 implementation boundaries and future task-scoped approval, including shared modules frozen in the original Stage 1 scope. R means read; W means write only within an explicitly approved task; a dash grants no write. Unlisted neighboring files do not gain authority automatically. Historical changes are not permanent write permission.

### Roles

| Role | Boundary |
|---|---|
| Planner | Read relevant requirements, interfaces and dependencies; propose a plan; no implementation writes |
| Builder | Approved implementation/test/document paths only; no permanent directory-wide write grant |
| Verifier / CI | Read source, Diff, tests and results; verify without editing the business files under review |
| Human Supervisor | Approve scope/cross-module changes and decide commits/merge; safety changes still need ADR and owner review |

### Stage 5 implementation whitelist

All W entries require task approval; their inclusion records the supplied M1–M4 scope, not permission to alter unrelated investment behavior.

| File/group | Planner | Builder | Verifier | Supervisor | Scope |
|---|---|---|---|---|---|
| `src/tradingagents/reliability.py` | R | W | R | R/W | Classification, safe FailureInfo, RecoveryBudget, recorder port |
| `src/tradingagents/agents/structured.py` | R | W | R | R/W | Propagation and allowed text fallback, existing signatures |
| `src/tradingagents/default_config.py` | R | W | R | R/W | Timeout/budget configuration and validation |
| `src/tradingagents/llm_clients/factory.py` | R | W | R | R/W | Single-request timeout and supported-client forwarding |
| `src/tradingagents/dataflows/router.py` | R | W | R | R/W | Configured Vendors, bounded idempotent reads and switch accounting |
| `src/tradingagents/dataflows/vendors/yahoo/common.py`, `src/tradingagents/dataflows/vendors/reddit.py` | R | W | R | R/W | Internal retry ownership; no duplicate budget |
| `src/cli/audit.py` | R | W | R | R/W | Audit lifecycle, atomic persistence, four outcomes, redaction/isolation |
| `src/cli/run.py`, `src/cli/main.py` | R | W | R | R/W | Run lifecycle and Baseline command wiring |
| `src/cli/stats_handler.py` | R | W | R | R/W | Observable usage/calls; existing statistics interface |
| `src/tradingagents/baseline.py` | R | W | R | R/W | Read-only aggregation, validation and pairing |
| `examples/baseline_manifest.json` | R | W | R | R/W | Synthetic example, not actual six-case evidence |
| `test/offline/test_m1_reliability.py`, `test/offline/test_structured_agents.py` | R | W | R | R/W | Classification, allowed/forbidden fallback |
| `test/offline/test_m2_audit.py`, `test/offline/test_m2_recovery.py` | R | W | R | R/W | Outcomes, observer faults, budget/Router behavior |
| `test/offline/test_vendor_routing.py`, `test/offline/test_vendor_errors.py`, `test/offline/test_cli_display.py`, `test/offline/test_cli_no_console.py` | R | W | R | R/W | Approved Vendor/CLI compatibility regression |
| `test/offline/test_baseline.py` | R | W | R | R/W | Read-only input, pairing, metrics and negatives |
| `test/offline/test_cli_memory_log.py`, `test/offline/test_research_enabled.py` | R | W | R | R/W | M4 persistence/outcome and S2 fallback integration |

### Documents, experiment data and other stages

| File/group | Builder boundary | Ownership/approval |
|---|---|---|
| `docs/ai-use-log.yaml` | Append actual assistance and results | Do not change the checker or disguise Agent/model identity |
| `docs/experiments/stage5/baseline/` three publication files | Approved archival publication only; no changed experiment values | Frozen evidence is read-only in this alignment task |
| D1 registry, Blueprint, new Stage 5 ADR, Stage 5 sections in D2/D3/D4 | Approved incremental documentation work | Preserve all existing Stage 1–4 content |
| Graph and `src/tradingagents/agents/state.py` | No Stage 5 write | Cross-stage approval required |
| S1–S4 business Agents, Trader, PM and approval logic | Relevant interfaces read-only | Corresponding owner implements business changes; S4 owns local PM recorder wiring |
| `AGENTS.md`, `Prompt.md`, `.opencode/**`, `.agent/**` | No ordinary feature-task write | Separate governance authorization; the current task authorizes listed D3 integration only |
| `.github/workflows/**`, gate checkers and gate tests | No write for this task | Separate team governance work; do not weaken acceptance |
| Other paths | No implicit authority | Separate explicit approval |

### Ordering and enforcement

The JSONC file is a course-specific governance artifact, not a verified native OpenCode configuration. The original Stage 1 block is retained in full, in its original order. A clearly marked Stage 5 (S5) block is appended after the legacy catch-all. Under the intended last-match semantics, its compatibility entries restate the existing read-only baseline and five specific Stage 1 grants, followed by task-scoped Stage 5 ask rules and final protections. This preserves the already reviewed effective policy without deleting Stage 1 content or granting new Stage 1 authority; the legacy catch-all cannot swallow the later S5 block.

The original Stage 1 guardrails/analyst permissions and two ADR-002 additive wiring permissions remain. Stage 5 ask means that a concrete approved task is required, not that historical ownership grants future writes. Role and task constraints continue to apply even when a path matches.

Actual machine enforcement depends on the active tool configuration and independently observed checks; JSON parsing and the repository checker do not prove OS sandboxing or native CLI enforcement. This task uses a local representative-rule evaluator and leaves the CI checker unchanged. Safety/permission policy requires human review before merge.

Shared Helper, Factory, Router or CLI work lists exact files, affected callers and regression tests before implementation. Verifiers report failure without changing business code to erase it. Related requirements: `ARCH-EA-003`, `REQ-INV-024`; ADR-006 documents the ordering and authority boundaries.

## Stage 2 — File Permissions for Bull/Bear Research and Research Manager

This section documents Stage 2 file-level boundaries under ADR-004 (`ARCH-EA-004`), complementing Stage 1 (§2) and Stage 5 above. R = read; W = write within approved Stage 2 scope; — = no write permission.

### Stage 2 implementation whitelist

| Path | Planner | Builder (Stage 2) | Verifier | Supervisor | Scope |
|---|---|---|---|---|---|
| `src/tradingagents/agents/researchers/**` | R | **W** | R | R/W | Bull/Bear nodes; preserve factory signatures & pre-LLM reuse check |
| `src/tradingagents/agents/managers/research_manager.py` | R | **W (guarded)** | R | R/W | 2-call budget, CR-safe 3-section handoff, Hold, fail-closed runtime |
| `src/tradingagents/agents/research_support/**` | R | **W** | R | R/W | Quality/brief/claims/fact-check/private Manager plan & validators |
| `test/offline/test_research_*.py`, `test/offline/test_stage2_*.py` | R | **W** | R | R/W | Deterministic Stage 2 offline & cross-stage acceptance suites |
| `src/tradingagents/agents/state.py` | R | **W (ADR-004 additive only; human review)** | R | R/W | Optional `research_state: NotRequired[dict]`; preserve `analyst_quality` & S3 keys |
| `src/tradingagents/graph/conditional_logic.py`, `graph/trading_graph.py` | R | **W (ADR-004 Stage 2 wiring only; human review)** | R | R/W | Bounded cross-round routing & `RESEARCH_SCHEMA_VERSION` checkpoint signature |

### Frozen shared paths and cross-stage protections

- `src/tradingagents/agents/schemas.py` is **frozen for Stage 2** (`EnhancedResearchPlan` / `ManagerDisposition` live privately in `research_support/manager_plan.py`).
- Stage 1 (`guardrails/**`, `agents/analysts/**`), Stage 3 (`agents/trader/**`, `agents/risk_mgmt/**`, `agents/stage3_*.py`), Stage 4 (`portfolio_review/**`, `agents/managers/portfolio_manager.py`), and Stage 5 (`reliability.py`, `baseline.py`, `src/cli/**`, `dataflows/**`, `llm_clients/**`, `default_config.py`) are **read-only** for Stage 2.
- `.opencode/**`, `.agent/**`, `.github/**`, `prompts/**`, `.env*`, `*.pem`, `*.key`, and `.git/**` remain human/supervisor-maintained or denied; `.opencode/permissions.jsonc` appends Stage 2 rules as a last-match block after the Stage 5 block while keeping sensitive files denied at the end.
