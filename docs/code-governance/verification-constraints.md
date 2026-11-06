# Verification Constraints

> Rule: every fit criterion has at least one test; every invariant has at least one test that fails when violated; each test references the requirement/invariant it verifies; each round runs the full regression (zero regression); verification has three tiers: structural, regression, and behavioural.

## 1. Three Verification Tiers

| Tier | Content | Tool / Evidence |
|---|---|---|
| **Structural** | Import direction, module boundaries, permissions, architectural fit | `ruff check .` (including isort rules), code review, `docs/code-governance/structural-constraints.md` |
| **Regression** | All existing tests pass (zero regression) | `python -m pytest test/offline` (1368 cases; 3 known macOS-only failures) |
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
