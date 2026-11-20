# opencode Behaviour Rules (Always On)

> Always-on rules for the coding agent. Where this file and `AGENTS.md` disagree, `AGENTS.md` wins.

1. **Session start**: read `AGENTS.md`, then follow its §2 reading order before writing any code.
2. **Plan gate**: first produce an execution plan (traceability / interface / scope / testing / steps) and **stop for human approval**; do not edit files before approval.
3. **Tests first**: for each step, write failing tests first, submit them, and obtain human approval before implementing (Test Approval Gate).
4. **Scope discipline**: write only in the paths allowed by `AGENTS.md` §4; never touch frozen paths; if a frozen path must change, **stop and report**.
5. **Export surface**: keep `TOOLS`, `WRAP_UP`, `create_*_analyst`, and `take_turn` signatures unchanged; never rewrite report text.
6. **Fail-closed**: analyst runtime exceptions are not absorbed and never become degraded reports.
7. **Verification**: after every change run `ruff check .` and `python -m pytest test/offline`; existing tests must show zero regression.
8. **No commits**: never run `git commit`, `git push`, force-push, or create a PR; the supervisor commits after review.
9. **No network**: tests must not use the network, real APIs, or credentials; do not add third-party dependencies.
10. **Documentation discipline**: `docs/**`, `AGENTS.md`, `Prompt.md`, and `prompts/**` are human-maintained and read-only for the agent; report documentation gaps.
11. **AI-use log**: for any change to `src/**`, `test/**`, or `prompts/**`, remind the supervisor to update `docs/ai-use-log.yaml` (agent, model, session, paths, verification, human review).
12. **Stop conditions**: if requirements conflict with code, the plan is infeasible, or scope must expand, stop and provide the minimal viable alternative.

## Stage 5 — Coding-Agent Behavior Rules

1. Read current AGENTS, requirements, ADR-006, interfaces, source, callers, tests and Prompt before editing. Old summaries are not source facts.
2. Derive architectural drivers, compare only necessary tactics, name components/interfaces/constraints/files/tests and obtain actual plan approval.
3. Define positive and negative tests first; obtain the Test Approval Gate before implementation. Never delete, weaken or skip existing tests to manufacture success.
4. Use small verifiable steps. Review normal paths, P0/P1, contracts, safety and regression without unrelated scope expansion.
5. Historical Stage 5 ownership is not permission. Shared Helper, Factory, Router, Vendor, CLI and existing-test changes need exact task scope. Do not replace S1–S4 business ownership.
6. Runtime timeout/auth/rate/network/Provider/unknown failures propagate. Do not invent Buy/Sell/Hold, successful status, tokens or SDK attempts.
7. Extra application retries default to zero and require shared-budget permission for approved idempotent reads. Technical fallback requires an actual Structured/Vendor switch, never Hold/REVIEW.
8. Observer failures preserve Graph results and original exceptions. No Stage 5 State channel or unapproved checkpoint-recovery mechanism.
9. Offline tests use fakes; Audit excludes complete Prompts, Responses, raw exceptions, keys, headers and private absolute paths. Live experiments require human authorization.
10. Report actual targeted/full offline and `ruff check --no-cache .` results, failures/skips and environment limits. Unexecuted tests/hosted CI are not PASS.
11. Submit actual Diff/results for review. Git writes require explicit authorization. Do not edit workflows, AI-use checkers or gate tests to make a feature pass.
12. Requirements, ADRs, invariants, traceability and source evolve together. Append only the approved Stage section. Record actual Agent, model, session and verification; report fixed CI identity conflicts honestly.
13. Pause out-of-scope edits for material contract/requirement conflicts, missing cross-stage authority, safety changes or dependencies; explain concrete impact and the smallest resolution.
