# ADR-003 Stage 4 Portfolio Review Boundary

- **Status**: Accepted for the current Stage 4 implementation
- **Scope**: Portfolio Manager approval, simulated account application, future review, and memory feedback

## Decision

Stage 4 receives a validated non-executable Stage 3 handoff and supplied account/price snapshot. It computes deterministic Rule-based Reference and approved quantities, records binding constraints, and optionally applies the approved result to a local idempotent account store. Future review distinguishes ACTUAL, REFERENCE, and HOLD and delegates validated feedback to the existing memory log.

The existing Portfolio Manager output fields remain compatible. Stage 5 technical fallback recording is attached only at the actual structured-to-free-text switch. Normal HOLD, quantity reduction, unresolved business review, and pending future review are business states and do not create technical fallback events.

## Verification

Focused Stage 4/reliability tests pass 124 cases. Full offline testing on the current master passes 1627 cases with three known macOS Windows-lock baseline failures.

## Open items

The final Stage 3 control/vote schema, full DecisionRecord/ReviewRecord persistence, memory admission policy, and live account adapter require later interface agreement.
