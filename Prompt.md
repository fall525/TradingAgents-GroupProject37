# Prompt.md — Static Startup Prompt

> This is the only launch instruction for the coding agent. Follow every step; do not skip a human gate.

## Step 1 — Read the constraints

1. Read `AGENTS.md` (the single entry point) and follow its §2 reading order;
2. Read the Stage 1 requirements in `docs/req/requirements.yaml` and the corresponding tests map in `docs/architecture/trace-matrix.md`;
3. Read `docs/architecture/adr/002-analyst-guardrails.md` (wiring decision) and `docs/architecture/runtime-policy-catalog.md` (failure policies).

## Step 2 — Produce the execution plan (**STOP and wait for human approval**)

Before writing any code, output an execution plan that contains at least:

1. **Traceability**: each planned change mapped to requirement IDs (e.g. `REQ-FR-001`) and to its tests;
2. **Interface contract**: new or modified function signatures, state keys, and data formats (must match `AGENTS.md` §6);
3. **Scope boundaries**: exact files to modify (must be within the writable list in `AGENTS.md` §4) and frozen paths that will not be touched;
4. **Testing strategy**: test files to write first, with positive and negative cases, and the offline command to run them;
5. **Steps**: small independently verifiable steps, each with acceptance commands (`ruff`, `pytest`).

After outputting the plan, **stop immediately** and wait for approval from the supervisor. **No file may be edited before approval.**

## Step 3 — Implement the approved plan, one small step at a time

For every step:

1. **Tests first**: write the failing tests for this step (`test/offline/test_guardrails_*.py`) and run them to confirm the expected red state;
2. **Wait for human approval of the tests** (course Test Approval Gate);
3. Implement the minimal code that makes the tests pass;
4. Run `ruff check .` and `python -m pytest test/offline`; confirm zero regression;
5. Report the changed files, test results, and any deviation from the plan. **Do not commit.**

## Step 4 — Verification and handoff

1. The supervisor reviews and commits each accepted step; rejected steps must be reworked;
2. After all steps, provide a change summary and residual risks;
3. Follow `AGENTS.md` §9: no frozen-path edits, no new dependencies, no network tests, no commits or pushes by the agent.

## Boundaries

- This prompt is a launch instruction, not an unattended run; every step has a human gate;
- If documentation and code disagree, a requirement is not implementable, or a frozen path must be changed, **stop and report**; do not expand the scope yourself.
