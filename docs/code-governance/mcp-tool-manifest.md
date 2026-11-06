# MCP / Coding-Agent Tool Manifest

> The tools the coding agent may call, and which roles may call them. This
> project does not run an MCP server; the manifest covers the built-in
> file/shell tools used by the coding agent plus the human gates that bound them.
> The machine-readable path rules are in `.opencode/permissions.jsonc`; the
> behavioural rules are in `AGENTS.md` and `.opencode/rules.md`.

## 1. Roles

| Role | Description | Default tool access |
|---|---|---|
| Planner | Reads requirements, architecture and code; produces the execution plan | Read-only file tools; no writes, no mutating shell |
| Builder | Implements approved tests and code in the whitelisted paths | File read/write in whitelisted paths; shell for lint/test |
| Verifier | Runs lint, tests and structural checks; reports results | Read-only file tools; shell for lint/test |
| Supervisor (human) | Approves plans/tests, reviews diffs, commits and pushes, updates the AI-use log | Full authority; never bypasses ADR/review |

## 2. Built-in tools

| Tool | Planner | Builder | Verifier | Constraints |
|---|---|---|---|---|
| File read (`Read`/`cat`/`grep`/`find`) | Allow | Allow | Allow | Never print credentials or provider keys |
| File write/edit | Deny | Allow inside `src/tradingagents/guardrails/**`, `src/tradingagents/agents/analysts/**`, `test/offline/test_guardrails_*.py`, and the two approved wiring edits | Deny | Frozen paths require an ADR and human approval |
| Shell — lint | Allow (read-only) | Allow | Allow | `ruff check .`; use `--no-cache` locally |
| Shell — tests | Allow (read-only) | Allow | Allow | `python -m pytest test/offline`; no network in offline tests |
| Shell — git read | Allow | Allow | Allow | `git status`, `git diff`, `git log` only |
| Shell — git write | Deny | Deny | Deny | Only the supervisor commits/pushes |
| Shell — package install | Deny | Deny | Deny | No new runtime dependencies; CI installs gate tooling |
| Network / live APIs | Deny | Deny | Deny | Live tests are run explicitly by a human with credentials |

## 3. MCP servers

None. The project does not depend on an MCP server. If a future stage adds one,
its tools and allowed roles must be appended here and to
`.opencode/permissions.jsonc` before use.

## 4. Enforcement

- `scripts/check_permissions.py` (CI) verifies the default-deny permission
  model, the guardrails/analyst rules, and the frozen-path/ADR rule.
- `scripts/check_exports.py` (CI) pins the analyst export surface.
- `scripts/check_ai_use_log.py` (CI) enforces the AI-use log gate.
- Human gates: plan approval before code, test approval before implementation,
  and supervisor review before every commit.
