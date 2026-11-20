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

## Stage 5 — Coding-Agent Tool Boundaries

Stage 5 uses existing file/Shell tools and Planner, Builder, Verifier and human Supervisor roles. It adds no MCP server or trading tool. Every operation remains within actual task approval and file permissions.

| Role | Purpose | Boundary |
|---|---|---|
| Planner | Read requirements, ADRs, interfaces/source; compare alternatives | Read-only files/Git; no implementation/test/permission edits |
| Builder | Approved tests and small implementation steps | Exact approved file writes and offline checks |
| Verifier | Independently compare requirements/invariants, tests and Diff | Read and verify without editing reviewed business code |
| Human Supervisor | Approve tests/plans/cross-module scope and decide acceptance/merge | Safety/governance changes require explicit review; delegated actions remain identified |

| Tool class | Planner | Builder | Verifier | Constraint |
|---|---|---|---|---|
| File search/read | Allow | Allow | Allow | Necessary context only; avoid secrets and sensitive raw records |
| File create/edit | Deny | Ask for approved exact paths | Deny | No implicit S1–S4 business writes |
| ruff / compileall | Allow | Allow | Allow | No business edits; controlled caches/temp outputs |
| Offline pytest | Allow | Allow | Allow | Fake LLM/data; no network; affected regression |
| Git status/diff/log/show | Allow | Allow | Allow | Verify actual baseline and scope |
| Git writes/push/PR | Deny | Deny without separate user authorization | Deny | Human-authorized workflow only; no force-push or gate bypass |
| Dependency installation | Deny | Deny without separate approval | Deny | Reuse existing environment; no unneeded runtime dependencies |
| Live/paid model or market API | Deny | Deny without separate approval | Deny | Approved experiment only; aggregation stays offline |
| CI/checker/permission edits | Deny | Deny in ordinary feature tasks | Deny | Separate governance authorization; never weaken the checker to pass a feature |

Read-only caller inspection across stages is allowed when relevant. A business defect in another stage is reproduced and handed to its owner with interface and risk evidence. Shared Helper/Factory/Router/CLI changes identify callers and obtain the required human approval.

JSONC supplies intended course path rules; AGENTS, role rules and approved plans narrow each task. Parsing and repository checks do not prove native OpenCode or OS enforcement. Deliver scope, Diff, requirement/test mapping, negative cases and actual lint/regression results. AI-use records actual tools and sessions; a fixed-identity gate conflict is reported rather than disguised or bypassed.
