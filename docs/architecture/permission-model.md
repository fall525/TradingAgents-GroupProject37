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
