# Project Covenant (.agent/rules.md)

This file is the long-term agreement between the team and the coding agent. Every session must follow it.

## 1. Abstraction Limits

- The coding agent handles only the **module scope declared for the current stage** (see `AGENTS.md` §4); it must not refactor frozen paths "while it is there".
- Do not introduce new abstraction layers (a custom event bus, scheduler, dependency-injection framework, etc.); extend the existing baseline rather than replace it.
- Every new module must appear in the module mapping in `docs/code-governance/structural-constraints.md`.

## 2. Dependency Constraints

- Do not add third-party dependencies;
- Dependency direction: `agents/analysts -> guardrails -> stdlib + dataflows`; reverse or cross-layer imports are forbidden;
- Do not duplicate shared logic: quality rules are implemented once, in `guardrails/checks`.

## 3. Test Independence

- Every feature includes at least **one negative test** (a case that must fail when the requirement is violated);
- Offline tests use fake LLMs/fake data and do not share mutable global state (each case uses its own `tmp_path`);
- Do not modify or delete existing tests to make new code pass.

## 4. Safety-Critical Changes

- Changes to safety-relevant paths (`graph/**`, `agents/tools.py`, `dataflows/**`, `llm_clients/**`, `default_config.py`, `prompts/**`) require:
  1. an architecture decision record (ADR);
  2. review by the corresponding owner;
  3. human approval.
- This stage allows only the two **purely additive** wiring edits in ADR-002; all other safety paths are frozen.

## 5. Context Freshness

- When requirements or design change, `AGENTS.md`, `docs/req/requirements.yaml`, and `docs/architecture/*` must be updated **within the same sprint**;
- Stale documentation is more dangerous than missing documentation: if the agent finds a docs/code mismatch, code wins, the discrepancy is flagged, and the supervisor decides;
- `docs/ai-use-log.yaml` must be updated for every AI-assisted code or prompt change.

## Stage 5 — Project Covenant

### Architecture and abstraction

Follow ADD: inspect existing Graph, Helper, Router and CLI capabilities, select minimal tactics driven by reliability, auditability, reproducibility and safety, then define approved interfaces/tests. Extend the baseline without replacing the Graph, adding an event bus, generic recovery platform, automatic cross-LLM switching or unnecessary dependencies.

Each responsibility has one primary module. Shared classification lives in reliability; actual callers own switches/additional calls. Baseline is offline and Audit does not determine ratings. Link responsibilities, trade-offs and invariants through ADR-006, Structural Constraints and Trace Matrix.

### Dependencies and contracts

- Preserve Graph topology, AgentState, analyst reports, business decision/rating fields, Structured Helper signatures and Router returns.
- Reliability does not depend on CLI/Graph/business Agents. Budgets/collectors remain outside State/Checkpoint; Stage 5 adds no cross-process resume.
- Runtime failures retain failure semantics. Fallback requires a real switch. Unknown/absent usage remains unknown; no default investment action.
- Other stages retain ownership. Provide reproductions, interfaces and regression requirements without unauthorized business edits.

### Tests and regression

Every behavior has a negative that fails on violation; invariants have concrete violation-catching cases. Fake LLM/data, temporary paths and independent run Scopes prevent shared-state contamination. Cover timeout, forbidden retry classes, concurrent budgets, Audit writes, four CLI outcomes and Hold/Pending denominators. Use affected tests and full offline regression without weakening assertions.

### Human authority

Shared Helper, Factory, Router and CLI changes require an existing requirement/reproduced failure, minimal rationale, exact files, regression scope and human approval. Safety paths also require ADR/owner review. Planners/Verifiers do not write implementation; Builders stay within the task whitelist. Human owners decide acceptance and merge; delegated actions must not be represented as personal human execution.

AI assistance does not approve its own tests or rewrite its gates. Report real errors, failed gates, risks and debt. Review controls material risks and supports delivery without repeatedly expanding into unrelated issues.

### Documentation freshness

Update affected D1/D2/D3/D4 and actual AI-use evidence within the same stage when requirements, design, interfaces, tests or permissions materially change. Preserve earlier stages and historical outcomes. Verify uncertain facts against actual repository/evidence. Distinguish executed tests/experiments/CI/integration from plans; do not manufacture past approval. Fixed Agent/model gate constraints do not authorize false logging.
