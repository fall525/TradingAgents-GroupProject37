# ADR 003 Stage 3 Integration and Completed Result Approval

## Status

Proposed for source-owner review.

## Context

The shared baseline provides quality envelopes, research validation, portfolio approval primitives and runtime reliability facilities. The completed Stage 3 increment supplies guarded discussion and optional final voting. Integration also needs to preserve the original handoff after portfolio judgment and bind any numerical approval to explicit inputs and any required accepted business review.

## Decision

Retain the research interface, control v6, vote v4 and portable graph layout. Strengthen existing action, text, JSON and quality checks. Include stage3_checks=interop-v2 in run identity so older pending work is not silently resumed under the new boundary checks.

Keep only stage3_control and stage3_vote as added top-level channels. Before portfolio judgment, copy the validated receipt and risk snapshot. After validating the manager update, store them as stage3.portfolio_record.v1 inside risk_debate_state["stage3_handoff"]. Keep the original pre-manager reader and add a completed-result reader that revalidates this record, including after saved-state reload.

Connect completed manager results to the existing Stage 4 stock simulation through an explicit approval bridge. Validate manager rating and decision agreement, supported instrument identity, finite typed snapshots, sizing rules, limits and quote boundary. Map the five advisory ratings to the three approval actions. Supply review status explicitly instead of using the primitive's default CLEARED value.

A required business review binds to the receipt, manager judgment, memory inputs, full snapshot, rule and limits. An accepted disposition must match that evidence. The bridge returns a separate simulated outcome and does not write an external account or place an order.

Narrow shared repairs clear prefetch staging, bound upstream summary size, record the Portfolio Manager's one eligible text fallback, classify actual SDK runtime failures, isolate CLI runs and preserve memory record boundaries. The approval engine validates direct construction and applies transaction limits to both buying and selling. Optional approval audit counts remain separate from advisory outcome and technical fallback.

## Alternatives

| Alternative | Reason |
| --- | --- |
| Redesign all Stage 3 persisted schemas | Unnecessary because strengthened validation can keep the existing formats |
| Validate a completed Judge dictionary with the original reader | Incorrect because it is no longer the pre-manager risk snapshot |
| Add another top-level receipt channel or graph node | Unnecessary because a nested versioned record preserves evidence |
| Infer account inputs from model prose | Rejected because numerical approval requires explicit validated inputs |
| Treat READY or the low-level review default as approval | Rejected because processing state does not establish accepted business review |

## Verification

Run baseline and integrated regression separately. Exercise actual graph and CLI paths with fixed inputs, both voting modes, saved result reload, five rating mappings, pending and cleared review, stale bindings and malformed numerical inputs. Include real SDK exception objects and sequential run-isolation cases. Extract the full-source archive and compare its declared file hashes. Copy its contents into the matching clean personal branch while retaining Git history and local environment settings. Final counts and warnings belong to docs/stage03/governance/delivery-manifest.json.

## Consequences and limits

Source owners review the shared permission scope and integration decision. Committed change gates, branch CI and pull request review form the merge workflow.

This implementation supplies deterministic simulation and integration checks. The receiving application owns quote adapters, durable account transactions, review authority and broker integration. Digests detect inconsistent inputs, while access controls protect the state and evidence store.

## Latest master receiving and account path

The integrated graph also exposes the master's approve_portfolio entry. That entry supplies its saved risk-round and voting configuration to the Stage 4 pipeline. The pipeline reuses approve_stage3_candidate, preserving completed-receipt validation and the bound business-review requirement. A plain CLEARED string does not clear an integrated candidate. The standalone numerical primitives remain available for legacy callers.

Optional AccountStore application follows approved numerical validation. Duplicate requests must match the complete supplied snapshot and approval identity. A changed request is rejected even if its resulting balance matches an older request. Failed persistence restores the in-memory ledger before the error propagates. This is a local simulation ledger with caller-supplied account inputs.

Future outcome review treats an explicit zero fill as HOLD and rejects fills above the approved quantity. Its signed price-change return is not account-level profit or measured benchmark-relative alpha. Existing public account and outcome-review signatures remain unchanged. The PortfolioReviewOutcome adds an optional trailing review_binding field.

## Reopen conditions

Reopen this decision with the affected source owners when any of the following changes. The examples identify which part of the current contract needs another decision. [Stage 3 candidate evaluation](../../stage03/governance/evaluation-table.md)

| Trigger | What to review |
| --- | --- |
| **Execution or review authority.** Stage 3 would authorize an order, supply a quantity, or clear a restricted candidate. A receiving application would use an external account or broker. | Stage 3 and Stage 4 owners review who supplies prices, sizes the position and accepts a review bound to the completed decision. Compare the proposed path with the simulated approval and stale-review cases. [Approval bridge tests](../../../test/offline/test_stage3_approval_bridge.py) |
| **Supported assets.** Numerical approval expands beyond the current stock contract, or a supported and an unsupported instrument share the same normalized identifier. | The Stage 4 receiver and Stage 3 bridge owner agree on instrument identity, quote units and quantity rules. Check a blocked pair alongside valid share-class and regional stock examples. [Stock eligibility tests](../../../test/offline/test_stage3_approval_bridge.py) |
| **Persisted state or replay.** A change to control v6, vote v4, the nested `stage3.portfolio_record.v1`, or saved rounds and voting mode changes how a checkpoint is interpreted. | The graph and receiving owners decide whether to migrate the old record or reject it. Exercise a saved pre-change result as well as a fresh run, checking the `stage3_checks=interop-v2` identity and completed receipt. [Integrated replay tests](../../../test/offline/test_stage3_stage4_integrated.py) |
| **Analyst quality contract.** A producer changes the envelope keys, severity or meaning of absent metadata, or a consumer needs to modify a producer's report. | Stage 1 and Stage 3 owners check the same report with healthy, missing and malformed metadata. Compare evidence eligibility, the original report text and the review flag. [Quality compatibility tests](../../../test/offline/test_stage3_compatibility.py) |
| **Context budget.** The team requires a hard input-token limit for a role or for the full discussion, or measured inputs exceed a newly agreed budget. | Graph and runtime owners decide where to measure input and how to handle overflow. Measure with voting enabled and disabled at the supported round depths. Existing provider output limits measure a different quantity. [Current context boundary](../../stage03/governance/architecture-blueprint.md#context-and-budget-boundary) |

Record the changed assumption and the checkpoint, test case or measurement that exposed it. The affected owners can then compare alternatives and record their decision in this ADR.
