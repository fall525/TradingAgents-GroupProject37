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
