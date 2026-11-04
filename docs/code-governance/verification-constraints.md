# Verification Constraints

> Rule: every fit criterion has at least one test; every invariant has at least one test that fails when violated; each test references the requirement/invariant it verifies; each round runs the full regression (zero regression); verification has three tiers: structural, regression, and behavioural.

## 1. Three Verification Tiers

| Tier | Content | Tool / Evidence |
|---|---|---|
| **Structural** | Import direction, module boundaries, permissions, architectural fit | `ruff check .` (including isort rules), code review, `docs/code-governance/structural-constraints.md` |
| **Regression** | All existing tests pass (zero regression) | `python -m pytest test/offline` (1259+ cases) |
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
ruff check .
python -m pytest test/offline
```

CI (`.github/workflows/ci.yml`, on pushes/PRs to `master`) runs the equivalent ruff, `pytest test/offline`, and `tradingagents --help`.

## 5. Known Baseline Exemptions (not regressions)

| Case | Cause | Impact | Handling |
|---|---|---|---|
| `test/offline/test_cache_writes.py::test_on_windows_*` (3 cases) | `errno.EDEADLOCK` does not exist on macOS (defined only on Windows/Linux); the tests simulate Windows locking | Local macOS only; Linux CI unaffected | Do not modify the tests; tracked in `docs/debt-register.md` |

## 6. Acceptance Evidence

- Per requirement: passing test output plus the corresponding commit;
- Per invariant: red/green record of the violation test;
- Semantic changes (prompts): a human evaluation record (`docs/architecture/evaluation-logbook.md`); offline tests must not be presented as a substitute.
