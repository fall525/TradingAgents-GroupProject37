# Verification Constraints

> Rule: every fit criterion has at least one test; every invariant has at least one test that fails when violated; each test references the requirement/invariant it verifies; each round runs the full regression (zero regression); verification has three tiers: structural, regression, and behavioural.

## 1. Three Verification Tiers

| Tier | Content | Tool / Evidence |
|---|---|---|
| **Structural** | Import direction, module boundaries, permissions, architectural fit | `ruff check .` (including isort rules), code review, `docs/code-governance/structural-constraints.md` |
| **Regression** | All existing tests pass (zero regression) | `python -m pytest test/offline` (1592 cases; 3 known macOS-only failures) |
| **Behavioural** | Fixed-sample assertions for new requirements/invariants | `test/offline/test_guardrails_*.py` (seeded-fault positives + clean negatives) |

## 2. Test Obligations for Requirements and Invariants

- Every entry in `docs/req/requirements.yaml` maps to a test in `docs/architecture/trace-matrix.md`;
- Every entry in `docs/architecture/invariants.md` has at least one test that **fails when the invariant is violated**;
- Test files/cases cite the requirement ID (e.g. `REQ-FR-002`) or invariant ID (e.g. `INV-AN-3`) in their docstring or name;
- New tests use **fake LLMs / fake data / temporary directories**: offline, no network, no API keys.

## 3. Test-First and the Approval Gate

1. For every small feature, the **tests are written and submitted first** and approved by a human;
2. Before implementation, the tests must show the **expected red state**;
3. After implementation they turn green, and existing tests show zero regression;
4. Unapproved tests must not proceed to implementation.

## 4. Commands Per Round

```bash
conda activate tradingagents37
ruff check --no-cache .   # no-cache matches CI's fresh install
python -m pytest test/offline
```

CI (`.github/workflows/ci.yml`, on pushes/PRs to `master`) implements the D7 blocking gates:

| Gate | Workflow step | Command |
|---|---|---|
| 1. Test approval | Test approval gate | `python scripts/check_test_approval.py --base "$BASE_REF"` |
| 2. Static / contract / permission | Static analysis; Export-surface contract; Permission and frozen-path gate | `ruff check .`, `pip check`, `compileall`, `scripts/check_exports.py`, `scripts/check_permissions.py` |
| 3. Requirements schema | Requirements schema gate | `python scripts/validate_requirements.py` |
| 4. Semantic evaluation | Prompt semantic-evaluation gate | `python scripts/check_semantic_gate.py --base "$BASE_REF"` |
| 5. Regression | Run offline tests | `python -m pytest test/offline` |
| 6. AI-use log | AI-use log gate | `python scripts/check_ai_use_log.py --base "$BASE_REF"` |

Branch protection must additionally require the `checks` job and human review for safety-critical paths; that is a GitHub repository setting, not a workflow file.

## 5. Known Baseline Exemptions (not regressions)

| Case | Cause | Impact | Handling |
|---|---|---|---|
| `test/offline/test_cache_writes.py::test_on_windows_*` (3 cases) | `errno.EDEADLOCK` does not exist on macOS (defined only on Windows/Linux); the tests simulate Windows locking | Local macOS only; Linux CI unaffected | Do not modify the tests; tracked in `docs/debt-register.md` |

## 6. Acceptance Evidence

- Per requirement: passing test output plus the corresponding commit;
- Per invariant: red/green record of the violation test;
- Semantic changes (prompts): a human evaluation record (`docs/architecture/evaluation-logbook.md`); offline tests must not be presented as a substitute.

## Stage 5 — Verification Constraints

### Three tiers

| Tier | Content | Tools/evidence |
|---|---|---|
| Structural | Reliability dependencies; Helper/Router/CLI contracts; permissions and D1 Schema | Ruff, export/permission/requirements scripts, API Diff and module review |
| Regression | M1–M4 behavior and existing Graph/Agent/Router/CLI contracts | `python -m pytest test/offline` |
| Behavioral | Categories, propagation, timeout/budget, actual fallback, four outcomes and aggregation | M1/M2/Baseline tests; fake LLM/Graph, MockTransport and injected faults |

### Requirement and invariant obligations

- BAS-001: Baseline tests verify fixed cases, aggregation, denominators and exact case_id pairing. Frozen Original outputs supply actual experiment facts; they do not prove Candidate execution or native strict-Manifest compatibility.
- AUD-001: M2/CLI tests verify success, review_required, failed, interrupted, redaction, atomic writes and observer isolation.
- FR-001: M1 tests verify safe categories; damaged HTTP JSON and unknown errors do not trigger free-text.
- FR-002: M1/M2/Vendor tests verify request timeout, runtime propagation and bounded idempotent reads.
- FR-003: Test one record for actual switches, zero without switching, and no runtime fallback. Exercise the actual PM branch; a shared-Helper test is insufficient. The handoff reports local PM wiring/review; current test results remain separate evidence.
- INV-S5-1–INV-S5-5: Trace Matrix maps invalid outcomes, Audit I/O, interface changes, metric errors and duplicate fallback to violation-catching tests.
- Offline cases use fakes, temporary data and frozen fixtures without real model credentials or network calls.

### Test-first and approval

Define requirements, invariants, interfaces and tests, then obtain human approval before implementation. Establish Red/reproduction, verify Green and run existing regression. Unapproved safety changes do not proceed; other-stage work needs its owner's authority. Review prioritizes P0/P1, compatibility, safety and regression; ordinary follow-up covers nonblockers.

```bash
ruff check --no-cache .
python -m pytest test/offline
python scripts/validate_requirements.py
python scripts/check_exports.py
python scripts/check_permissions.py
```

GitHub Test Approval, Static/Contract/Permission, Schema, Semantic, Regression and AI-use gates remain those in the unchanged workflow. Local execution does not establish hosted CI or Branch Protection success. The course permission artifact requires independent runtime-enforcement evidence.

### Historical handoff evidence

These are attributed archival summaries, not current-suite totals, recreated approvals or results newly executed by this documentation task. Later historical-source reruns are separate cycles with different counts.

| Round | Reported evidence |
|---|---|
| M1 | 109 focused passes; 1326 offline passes / 3 skips |
| M2 | 206 independent focused passes; development offline 1373 / 3 |
| M3 | T01–T10 passed; offline 1509 / 3 |
| M4-A3 | Red 2 passed / 4 failed; Green 6 passed; related regression 205 passed |
| M4-C | Offline 1616 / 3; Ruff/Compile/Pip/Export/Test Approval/Semantic/Permission passed; local AI-use gate initially failed |
| M5 Original | Six fixed cases; published Manifest/CSV/summary match the accepted B6/B7 format and metric data |

Current alignment verification is delivered separately with commands, exit codes, environment and limitations. Historical verdicts, known failures and skipped cases are retained rather than replaced by a later run's success.
