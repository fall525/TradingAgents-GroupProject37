# Prompt.md — Static Startup Prompt

Start with `AGENTS.md`. Use this prompt to plan and verify the assigned change. Advance one approved step at a time.

## 1. Read the assignment and constraints

- Read `AGENTS.md` and follow its reading order. Confirm the assigned stage, working branch, baseline, and exact scope.
- Read the relevant entries in `docs/req/requirements.yaml` and their verification mappings in `docs/architecture/trace-matrix.md`. Read the architecture blueprint and the applicable ADRs, invariants, runtime policies, integration contracts, and verification constraints.
- Inspect the current code, affected callers, tests, and working-tree changes. Check the permitted paths in `AGENTS.md` and `.opencode/permissions.jsonc`. Keep each stage's authorization within its assigned scope, including cross-stage work that needs source-owner review.

## 2. Submit an execution plan and wait for human approval

For each planned step, provide:

1. **Traceability** — affected requirement and invariant IDs, applicable ADRs, and the tests or evidence that verify them.
2. **Interface contract** — affected signatures, state keys, data formats, failure behavior, and handoffs. Identify compatibility obligations.
3. **Scope boundaries** — exact proposed files, affected callers, frozen paths, and any safety-critical or cross-stage approvals needed.
4. **Testing strategy** — test-first cases, including normal behavior and at least one negative case for each feature. Specify the offline commands, expected failure before implementation, and acceptance criteria. Map each fit criterion and affected invariant to verification.
5. **Steps** — small, independently verifiable changes with acceptance checks and a reviewer handoff for each step.

**Stop after presenting the plan. Wait for explicit human approval before editing any file or generating implementation code.** Report conflicting requirements, permissions, or required frozen-path changes to the supervisor for a decision. A safety-critical change requires an applicable architecture decision and human approval.

## 3. Build and verify the approved step

1. For a behavior change, write the approved-scope tests first. Run them to reproduce the expected failure and show the results for the **human Test Approval Gate**. Stop for approval of the tests before implementing the behavior.
2. Make the smallest approved implementation change. Preserve the integration contracts and existing regression coverage.
3. Run the focused, structural, and offline regression checks, including `ruff check --no-cache .` and `python -X utf8 -m pytest test/offline`. Record actual failures, skips, known exceptions, and any checks that could not run.
4. For a runtime prompt or model change, submit the fixed-set evaluation and the required versioned evidence for human semantic review. Use offline fixtures by default. Live or paid verification requires separate human authorization.
5. Report the files changed, requirement-to-test evidence, commands and results, deviations, and remaining risks. Identify related traceability, evaluation, or AI-use records for the supervisor to review. Preserve actual session details and human decisions.

## 4. Hand off and wait

Stop after the verification report. The human supervisor accepts or rejects the step and decides whether the next step can begin. The supervisor owns commits, pushes, and pull requests. Preserve protected files, dependencies, existing tests, and governance rules under `AGENTS.md`; raise any required exception for explicit review.
