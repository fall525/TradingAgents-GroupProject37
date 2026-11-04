# Technical Debt Register

> Debt is recorded in AI-era categories: prompt rot, hallucinated dependencies, untouchable code, hidden dependencies, agent-induced bloat, evaluation debt, guardrail debt, and human/cognitive debt.
> Each entry states the location, category, impact, repayment trigger, and owner.

| ID | Category | Location | Description | Impact | Trigger | Owner |
|---|---|---|---|---|---|---|
| DEBT-001 | untouchable code / environment | `test/offline/test_cache_writes.py::test_on_windows_*` (3 cases) | `errno.EDEADLOCK` is absent on macOS, so the tests fail locally; Linux CI is unaffected | Local baseline is not fully green; manual triage required | Test changed, CI platform changed, or Python version changed | Stage 1 / team |
| DEBT-002 | evaluation debt | `guardrails/checks/degradation.py` (REQ-FR-004) | Price tolerance 1%, headline similarity 0.8, and the indicator whitelist are initial values, not calibrated on real data | Possible false positives/negatives | First full run; tune by measured false-positive rate | Stage 1 |
| DEBT-003 | prompt rot | Analyst prompts (REQ-COST-002) | The report length budget is not yet applied; prompt changes require the human semantic evaluation gate | Report token cost not yet bounded | Semantic evaluation scheduled | Stage 1 |
| DEBT-004 | guardrail debt | Audit coverage | The first-version audit does **not** cover analyst data-plane degradation (`status=partial/missing`); it covers failed runs and existing degradation sources only (team decision) | The audit cannot claim complete global degradation coverage | Baseline/audit needs broader coverage | Stage 1 + Stage 5 |
| DEBT-005 | hidden dependencies | `guardrails/ledger.py` <-> `dataflows/router.py` | REQ-FR-001 depends on router sentinel text (`NO_DATA_AVAILABLE:` / `DATA_UNAVAILABLE:`) and exception types; the contract is not enforced in code | A router wording change would silently break D-1 | Before any router change; new vendor | Stage 1 + Stage 5 |
| DEBT-006 | human/cognitive debt | Documentation | The blueprint currently covers the analyst-layer view only; other stages are appended by their owners | Team documentation incomplete | Before other stages' PRs are merged | Each stage owner |

## Maintenance Rules

- Every PR assesses whether debt is added or repaid;
- Debt must not accumulate silently: each entry states its trigger;
- Review the register at the end of every sprint.
