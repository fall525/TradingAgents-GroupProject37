# Technical Debt Register

> Debt is recorded in AI-era categories: prompt rot, hallucinated dependencies, untouchable code, hidden dependencies, agent-induced bloat, evaluation debt, guardrail debt, and human/cognitive debt.
> Each entry states the location, category, impact, repayment trigger, and owner.

| ID | Category | Location | Description | Impact | Trigger | Owner |
|---|---|---|---|---|---|---|
| DEBT-001 | untouchable code / environment | `test/offline/test_cache_writes.py::test_on_windows_*` (3 cases) | `errno.EDEADLOCK` is absent on macOS, so the tests fail locally; Linux CI is unaffected | Local baseline is not fully green; manual triage required | Test changed, CI platform changed, or Python version changed | Stage 1 / team |
| DEBT-002 | evaluation debt | `guardrails/checks/degradation.py` (REQ-FR-004) | Price tolerance 1%, headline similarity 0.8, and the indicator whitelist are initial values, not calibrated on real data | Possible false positives/negatives | First full run; tune by measured false-positive rate | Stage 1 |
| DEBT-004 | guardrail debt | Audit coverage | The first-version audit does **not** cover analyst data-plane degradation (`status=partial/missing`); it covers failed runs and existing degradation sources only (team decision) | The audit cannot claim complete global degradation coverage | Baseline/audit needs broader coverage | Stage 1 + Stage 5 |
| DEBT-005 | hidden dependencies | `guardrails/ledger.py` <-> `dataflows/router.py` | REQ-FR-001 depends on router sentinel text (`NO_DATA_AVAILABLE:` / `DATA_UNAVAILABLE:`) and exception types; the contract is not enforced in code | A router wording change would silently break D-1 | Before any router change; new vendor | Stage 1 + Stage 5 |
| DEBT-006 | human/cognitive debt | Documentation | The blueprint currently covers the analyst-layer view only; other stages are appended by their owners | Team documentation incomplete | Before other stages' PRs are merged | Each stage owner |

## Maintenance Rules

- Every PR assesses whether debt is added or repaid;
- Debt must not accumulate silently: each entry states its trigger;
- Review the register at the end of every sprint.

| DEBT-007 | hidden dependency / integration debt | Stage 4 handoff and memory | Current Stage 4 uses the normalized stage3.portfolio_handoff.v1 compatibility path and a thin memory adapter. The final stage3_control/stage3_vote schema and full memory admission policy are not yet integrated. | Cross-stage acceptance and future-memory guarantees remain incomplete | Stage 3 interface freeze and next Stage 4 integration round | Stage 3 + Stage 4 |
| DEBT-008 | boundary debt | Stage 4 external adapters | DecisionRecord/ReviewRecord and bounded memory admission are implemented for deterministic local simulation. Live account authenticity, reviewer authentication and benchmark-relative alpha remain application responsibilities. | Production integrations cannot claim live-account or benchmark guarantees | Add an approved external adapter contract and benchmark source | Stage 4 + receiving application |

DEBT-007 resolution note: the bounded local DecisionRecord/ReviewRecord admission path is now implemented and
covered by `test/offline/test_pm_records_memory.py`. The remaining boundary is the external receiving application,
which must supply the final Stage3 settings, reviewer authority and durable production adapters.

## Stage 5 — Technical Debt

| ID | Category | Location | Description | Impact | Repayment trigger | Owner |
|---|---|---|---|---|---|---|
| DEBT-009 | evaluation debt / hidden dependencies | `src/tradingagents/baseline.py`; published `baseline_manifest.json` | Native M3 aggregation requires a strict Manifest/native Decision Log. Original M5 preserves unset null parameters, native Pending and separate derived settlement in BAS-001.normalized.1. Native strict validation rejects that publication. | Treating the normalized Original as native input prevents a comparable aggregation; fabricated configuration or overwritten Pending is not a remedy. | When actual Candidate data is ready, verify an explicitly approved common adapter and metric consistency before paired comparison. | Stage 5 |
| DEBT-010 | evaluation debt / observability | `src/tradingagents/llm_clients/factory.py`; SDK retry/timeout observation | Unified timeout applies only to supported clients. The historical M1 handoff records Bedrock as not_available. Actual internal SDK HTTP attempts are not reliably observable; defaults are policy, not measured attempts. | Unsupported Providers lack verified request-timeout evidence and complete attempt counters. | Before an approved Bedrock/other unsupported-provider comparison, obtain actual Adapter evidence before extending statistics. | Stage 5 |

Stage 5 DEBT-009 was draft DEBT-007. It is renamed solely because the existing Stage 4 DEBT-007 identifies a different debt; that record and its resolution note remain unchanged. DEBT-010 retains its unoccupied ID.
