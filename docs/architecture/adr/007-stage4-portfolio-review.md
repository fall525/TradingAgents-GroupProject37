# ADR-007 Stage 4 Portfolio Review Boundary

## Status

Accepted for the current Stage 4 implementation.

## Context

The completed Stage 3 result contains advisory evidence and a non-executable
handoff. Stage 4 must turn that result into a deterministic, auditable portfolio
review while preserving the execution-authority boundary. The receiving path
also needs durable decision and future-review records so that later feedback can
be admitted once and can influence a later candidate conservatively.

## Decision

Stage 4 receives a validated `stage3.portfolio_handoff.v1` receipt together with
explicit account, price, baseline-rule and approval-limit inputs. It computes a
Rule-based reference quantity, an approved integer quantity and the binding
constraints without an LLM call. The handoff rejects
`execution_authorized=true`, and an approval result never places a broker order.

The existing Portfolio Manager output fields remain compatible. The local
structured-to-free-text fallback records its single technical fallback event at
the actual switch. HOLD, quantity reduction, business review and pending future
review remain business states and do not create technical fallback events.

The optional local `AccountStore` applies only an approved simulation result.
Duplicate requests replay only when their complete snapshot and approval
identity match. A changed request or stale account version is rejected.

Future review evaluates ACTUAL, REFERENCE and HOLD scenarios at one fixed
boundary. Missing observations remain PENDING and invalid identity, date, price
or quantity data become REJECTED. A complete review becomes ACCEPTED and is
admitted once per decision and evaluation window. Accepted history is filtered
by symbol and as-of dates and can only reduce a same-direction candidate within
its existing hard limit.

## Rationale

Deterministic sizing and fixed-window evaluation make the receiving boundary
replayable with offline fixtures. Keeping the records outside the graph state
avoids changing upstream checkpoint schemas. The separate account application
and memory-admission boundaries keep business review, historical learning and
execution authority independently auditable.

## Alternatives considered

| Alternative | Decision | Reason |
| --- | --- | --- |
| Infer quantity from Stage 3 prose | Rejected | Stage 3 supplies no approved integer quantity. |
| Add an LLM call for approval or review | Rejected | The required sizing, limits and review states are deterministic. |
| Recalculate or replace the Stage 3 vote | Rejected | Stage 4 receives the validated completed result and preserves its evidence. |
| Connect a live broker in this stage | Deferred | The current contract is a local simulation boundary. |

## Consequences and limits

The implementation provides deterministic local approval, atomic account
persistence, fixed-window review records and bounded historical influence. The
receiving application remains responsible for live quote and brokerage
adapters, authenticated reviewer identity, external retention and any
benchmark-relative alpha definition. Those boundaries are recorded in
`DEBT-008` and require a separately approved adapter contract before they can
be claimed as Stage 4 behavior.

## Verification

The focused Stage 4 suites cover approval, handoff, account replay and version
conflicts, ACTUAL/REFERENCE/HOLD review, record persistence, fixed-window
admission, P1 rating and REVIEW isolation, symbol identity and reduction-only
memory suggestions. The full offline suite is run separately because the
repository retains three known macOS failures in Windows-only lock simulation
tests (`DEBT-001`).

## Reopen conditions

Reopen this decision before changing any of the following boundaries:

- the Stage 3 handoff version or control/vote receipt shape;
- execution authority, supported assets or integer-share sizing;
- persisted `DecisionRecord` or `ReviewRecord` schemas and duplicate keys;
- fixed-window review semantics or the reduction-only memory policy;
- reviewer authentication, external account adapters or benchmark inputs.

Reopening requires a new architecture review, updated requirements and trace
entries, approved negative tests, and a recorded source-owner decision.

## ADD process

The decision was developed through the project ADD workflow. Requirements and
invariants were identified first, alternatives were compared against the
existing Stage 3 and Stage 4 contracts, the focused tests were reviewed before
implementation, and the implementation was checked with offline tests, Ruff
and the repository gates. Later P1 findings were addressed with regression
tests for PM-owned rating attribution, REVIEW isolation, exact review windows
and symbol identity. The delivery transcript records the human review points
and the verification evidence for this Stage 4 work.
