# ADR-003 Stage 4 Portfolio Review Boundary

- **Status**: Accepted for the current Stage 4 implementation
- **Scope**: Portfolio Manager approval, simulated account application, future review, and memory feedback

## Decision

Stage 4 receives a validated non-executable Stage 3 handoff and supplied account/price snapshot. It computes deterministic Rule-based Reference and approved quantities, records binding constraints, and optionally applies the approved result to a local idempotent account store. Future review distinguishes ACTUAL, REFERENCE, and HOLD and delegates validated feedback to the existing memory log.

The existing Portfolio Manager output fields remain compatible. Stage 5 technical fallback recording is attached only at the actual structured-to-free-text switch. Normal HOLD, quantity reduction, unresolved business review, and pending future review are business states and do not create technical fallback events.

## Verification

Focused Stage 4/reliability tests pass 124 cases. Full offline testing on the current master passes 1627 cases with three known macOS Windows-lock baseline failures.

## Open items

The final Stage 3 control/vote schema and bound review bridge are now supplied by the integrated Stage 3
receiving modules. Stage 4 now persists complete DecisionRecord and ReviewRecord values, keeps fixed-window
PENDING/REJECTED outcomes, admits ACCEPTED reviews once, and exposes an as-of, reduction-only memory suggestion.
Live brokerage/account adapters, authenticated reviewer identity, and benchmark-relative alpha remain outside
the simulated Stage 4 boundary.

## Completion addendum

The current implementation adds `records.py`, `ReviewPlan`/`evaluate_review`, `RecordStore`,
`AcceptedMemoryStore`, `admit_review`, and `suggest_reduction`. The new path preserves the original PM fields,
does not recalculate the Stage 3 vote, and never grants execution authority. The supplied master(6) snapshot
passes 199 focused Stage3/Stage4 cases and 2,956 offline cases with the three existing macOS failures in
Windows-only lock simulation tests. The local checkout reproduces 90 focused Stage4 cases and 1,722 passes,
with the same three macOS failures plus one sandbox cleanup failure in `test_no_data_handling.py`.
