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

| DEBT-007 | hidden dependency / integration debt | Stage 4 handoff and memory | Stage 4 now consumes the validated Stage 3 receiving bridge and implements bounded local DecisionRecord/ReviewRecord admission. The remaining dependency is the external application supplying final Stage 3 settings, reviewer authority and durable production adapters. | Production receiving applications must bind those external inputs before claiming end-to-end authority and retention guarantees | Add an approved external adapter and reviewer contract | Stage 3 + Stage 4 |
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

## Stage 2 — Technical Debt

| ID | Category | Location | Description | Impact | Repayment trigger | Owner |
|---|---|---|---|---|---|---|
| DEBT-011 | evaluation debt | `test/offline/test_stage2_*`, `docs/experiments/stage5/baseline` | No baseline-vs-Stage-2 token, latency, and cost comparison (`S2-NF-04` / `REQ-COST-004`) and no systematic Bull/Bear order-swap robustness benchmark have been executed yet | Cannot empirically quantify efficiency deltas or speaker-order sensitivity | Frozen Stage 5 baseline manifest comparison run and Candidate evaluation authorization | Stage 2 + Stage 5 |
| DEBT-012 | guardrail debt / hidden dependency | `src/tradingagents/agents/research_support/research_state.py`, `graph/` | Stage 2 runs a fixed bounded cross-round cap (no adaptive convergence early-stop), uses single-turn/conservative deduplication (no global cross-round semantic dedup), does not auto-export `research_state` into final run JSON / Stage 5 audit, and does not execute post-crash automatic checkpoint resume with external-call `exactly-once` deduplication | Fixed 2-round cost on obvious cases; post-run audit JSON lacks full Stage 2 debate trace; crash resume relies on snapshot compatibility checks only | Post-MVP reliability, Stage 5 audit expansion, and checkpoint recovery milestone | Stage 2 + Stage 5 |
| DEBT-013 | guardrail debt | `src/tradingagents/agents/research_support/fact_check.py` (`REQ-FR-034`) | Deterministic fact verifier enforces prices, RSI, units, dates, negation, and residual patterns only — not arbitrary natural-language semantic factuality | Subtle non-numeric factual distortions can pass deterministic offline checks | Semantic NLI / factual evaluation gate introduced | Stage 2 |
| DEBT-014 | human/cognitive debt / integration debt | Graph / Stage 5 run orchestration (`S2-X5-07`) | Only per-call `llm_timeout_seconds` (180s) exists; there is no whole-run global deadline across the multi-round research graph, and offline contract tests do not establish live market accuracy or return | Multi-call latency across full graph runs is bounded by round caps rather than a single wall-clock ceiling | System-level Stage 5 global deadline policy approved | Stage 2 + Stage 5 |
