# Trace Matrix — Analyst Layer (Stage 1)

> Traceability chain: User Story / Design -> Requirement ID -> Component -> Test (Pass/Fail) -> Monitoring / Evidence.
> IDs follow Appendix M (`REQ-FR / REQ-INV / REQ-COST / REQ-GOV`, `ARCH-EA`); the full registry is `docs/req/requirements.yaml`.
> Status: `approved` (approved, not implemented) / `implemented` / `verified`.

| Requirement ID | Requirement | Enforcing component | Verification (tests/commands) | Runtime monitoring | Status |
|---|---|---|---|---|---|
| REQ-FR-001 | Ledger records data-fetch failures (6 outcome classes) | `guardrails/ledger.py`, `guardrails/wrap.py` | `test/offline/test_guardrails_ledger.py` | `provenance[].outcome` (state + quality JSON) | verified |
| REQ-FR-002 | Failed dimensions are explicitly declared | `guardrails/checks/degradation.py` | `test/offline/test_guardrails_degradation.py` | `findings` (id=D-2) | verified |
| REQ-FR-003 | Failed dimensions carry no directional conclusions | `guardrails/checks/degradation.py` | `test/offline/test_guardrails_degradation.py` | `findings` (id=D-3) | verified |
| REQ-FR-004 | References to never-fetched data are detected | `guardrails/checks/degradation.py`, `guardrails/evidence.py` | `test/offline/test_guardrails_degradation.py`, `test_guardrails_integration.py` | `findings` (id=D-4) | verified |
| REQ-FR-005 | Currency consistency (ID-3) | `guardrails/checks/currency.py`, `guardrails/evidence.py` | `test/offline/test_guardrails_currency.py` | `findings` (id=ID-3) | verified |
| REQ-FR-006 | Envelope contract (12 fields) | `guardrails/envelope.py`, `guardrails/wrap.py` | `test/offline/test_guardrails_render_envelope.py`, `test_guardrails_integration.py` | `state["analyst_quality"]` shape | verified |
| REQ-FR-007 | Summary injection, 5 consumption RULES, configurable threshold (<=300 tokens) | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Whether the block appears in downstream prompts | verified |
| REQ-FR-008 | Quality data persistence | `guardrails/wrap.py` (writer) | `test/offline/test_guardrails_integration.py` | `quality/*.json` files | verified |
| REQ-FR-009 | Ledger records each fetch (tool/args/outcome/vendor chain) | `guardrails/ledger.py` | `test/offline/test_guardrails_ledger.py`, `test_guardrails_integration.py` | `provenance` records | verified |
| REQ-FR-010 | Guardrails disabled is fully inert | `guardrails/wrap.py`, `guardrails/config.py`, `guardrails/render.py` | `test/offline/test_guardrails_disabled.py` | No state key, files or findings | verified |
| REQ-COST-001 | Send-time compaction (15 rounds, >=50% reduction) | `guardrails/context.py`, `agents/analysts/turn.py` | `test/offline/test_guardrails_compaction.py` | Sent message length, digest markers | verified |
| REQ-COST-002 | Report length budget (<=900/1200 words) | Three analyst prompts | Semantic evaluation record | Prompt version files | proposed |
| REQ-INV-001 | Report text unchanged | `guardrails/wrap.py` | `test/offline/test_guardrails_integration.py` + existing tests | Byte comparison | verified |
| REQ-INV-002 | Export surface preserved | Analyst files, `turn.py` | `test_analyst_execution.py`, `test_structured_agents.py`, `test_post_screen.py`, `test_graph_end_to_end.py` | Import checks | verified |
| REQ-INV-003 | Fail-closed exceptions | `guardrails/wrap.py` | `test/offline/test_guardrails_fail_closed.py`, `test_guardrails_integration.py` | Exception type propagation | verified |
| REQ-INV-004 | render never raises | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Return type and empty-string behaviour | verified |
| REQ-INV-005 | Quality keys stable and read-only | `guardrails/envelope.py`, `guardrails/render.py` | `test/offline/test_guardrails_integration.py` | State key set | verified |
| REQ-INV-006 | Parallel merge | `agents/state.py`, `graph/setup.py` | `test/offline/test_guardrails_integration.py` | All four keys present | verified |
| REQ-INV-007 | Missing data is not presented as healthy | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | UNKNOWN/RULES in the summary block | verified |
| REQ-INV-008 | Rendered summary faithfully reflects the envelope | `guardrails/render.py` | `test/offline/test_guardrails_render_envelope.py` | Status/flags match the envelope | verified |
| ARCH-EA-001 | Wiring additive and limited to two files | ADR-002 | Code review + `git diff` | Change scope | verified |
| ARCH-EA-002 | Platform boundary (router / structured helper) frozen | Process | Code review + `git diff` | No files outside the writable set | verified |
| REQ-GOV-001 | Test Approval Gate | Process + `scripts/check_test_approval.py` | Human review checklist + git history + CI gate | Commit ordering | verified |
| REQ-GOV-002 | AI-use log Gate | Process + `scripts/check_ai_use_log.py` | `docs/ai-use-log.yaml` + review checklist + CI gate | Commit batch | verified |
| REQ-GOV-003 | Prompt-change Gate | Process + `scripts/check_semantic_gate.py` | `docs/architecture/evaluation-logbook.md`, `prompts/prompt_v*.yaml` + CI gate | Version records | implemented (gate; no prompt change this iteration) |

## Invariant -> Test

| Invariant | Verification |
|---|---|
| INV-AN-1 report text unchanged (REQ-INV-001) | `test_guardrails_integration.py` (byte-equality assertions) |
| INV-AN-2 export surface preserved (REQ-INV-002) | Four existing test files pass |
| INV-AN-3 fail-closed (REQ-INV-003) | `test_guardrails_fail_closed.py` |
| INV-AN-4 render safety (REQ-INV-004) | `test_guardrails_render_envelope.py` |
| INV-AN-5 key stability (REQ-INV-005) | `test_guardrails_integration.py` |
| INV-AN-6 parallel merge (REQ-INV-006) | `test_guardrails_integration.py` |
| INV-AN-7 missing is not healthy (REQ-INV-007) | `test_guardrails_render_envelope.py` |
| INV-AN-8 summary fidelity (REQ-INV-008) | `test_guardrails_render_envelope.py` |

## Verification Commands

```bash
ruff check --no-cache .
python -m pytest test/offline
python -m pytest test/offline/test_guardrails_integration.py -q
```
