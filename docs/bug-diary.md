# Bug Diary

> One entry per significant defect: symptom, reproduction, classification, root cause, fix, and the invariant gap it exposed.

## BUG-2026-11-04-01 — Three Windows lock-simulation tests fail on macOS

- **Symptom**: `pytest test/offline` reports three failures on macOS:
  - `test_cache_writes.py::test_on_windows_the_lock_is_waited_for_while_another_writer_holds_it`
  - `test_cache_writes.py::test_on_windows_a_lock_that_cannot_be_taken_is_reported_not_retried_forever`
  - `test_cache_writes.py::test_on_windows_a_held_lock_is_reported_when_not_waiting`
- **Reproduction**: `conda activate tradingagents37 && python -m pytest test/offline/test_cache_writes.py -q`
- **Classification**: environment / test portability (not introduced by this change; present at baseline `cc8963d`)
- **Root cause**: the tests use `errno.EDEADLOCK`, which does not exist on macOS (defined only on Windows/Linux; measured `hasattr(errno, "EDEADLOCK") == False` on Python 3.13 macOS).
- **Fix**: this stage does not modify the test (outside the Stage 1 scope; Linux CI is unaffected); tracked as DEBT-001 for the test owner.
- **Invariant gap exposed**: none (this failure does not involve a Stage 1 invariant); recorded as a known baseline exemption in the verification constraints.
