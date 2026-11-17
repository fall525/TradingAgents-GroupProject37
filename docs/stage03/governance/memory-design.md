# Stage 3 State and Recovery Design

Original reports, quality envelopes, research plan and run context remain in shared state. Risk history is append-only during guarded turns. The vote retains the initial proposal, fixed weights, policy, committed ballots, tally and final candidate digest.

Existing checkpoints retain committed node updates. A failed later request can resume without discarding earlier committed speeches or ballots. A logical commit is distinct from a physical provider request, so exactly-once external calls are not promised.

Control remains stage3.control.v6 and vote remains stage3.vote.v4. The portable graph marker remains, with stage3_checks=interop-v2 included in run identity. Saved configuration, voting mode, evidence policy and weights must match when resuming. A changed run signature selects a different checkpoint thread and starts fresh. Directly supplied incompatible control or vote state is rejected by its guard.

## Receiving evidence after judgment

The manager entry retains a validated receipt and original risk snapshot. After checking the manager's update, its wrapper stores stage3.portfolio_record.v1 inside risk_debate_state["stage3_handoff"]. Completed state therefore carries the original boundary even though the latest speaker is Judge.

Use read_stage3_portfolio_handoff() for pre-manager state. Use read_stage3_result_handoff() or graph.read_stage3_handoff() for completed state and reloaded full-state logs. The result reader reconstructs and validates the preserved boundary. Changed history, evidence or receipt fails validation.

Digests detect inconsistent or stale records. They do not authenticate a caller that replaces the state and its evidence together. Trusted storage and original run settings remain necessary.

## Business review and retention

The approval binding includes the receiving receipt, manager decision and rating, past context, memory note, full account and quote snapshot, sizing rule and limits. A supplied cleared disposition must refer to that binding. Changed inputs invalidate that disposition. If business review is still required, a matching accepted disposition is needed before approval.

Store the complete numerical inputs and review disposition for replay. The low-level provenance dictionary does not contain every numerical value. The optional Stage 4 AccountStore saves approved simulated account changes, with duplicate and version checks, but is not a complete input archive.

Stage 3 adds no separate store or result expiry policy. Successful graph and CLI runs automatically clear the completed-run checkpoint. Failed pending work remains available for a matching resume. The application defines retention, access and deletion for saved results and review records. Credentials must not be placed in those records.

Memory text preserves genuine record boundaries and explicit settlement state. Unsettled model text cannot become a resolved outcome merely by containing header-like text. A later genuine decision remains a separate entry. Future performance still requires actual outcome data and settlement.
