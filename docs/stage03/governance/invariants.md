# Stage 3 Invariant Register

| Invariant ID | Requirement and scope | Enforcer | Verification | Violation action |
| --- | --- | --- | --- | --- |
| S3-INV-ORDER | S3-D-1 always preserves ordered speeches and histories | Stage3Guard.wrap_risk | Wrong-role and overwritten-history cases in test_stage3_contract.py and real graph controls | Raise the contract error before committing the update |
| S3-INV-BALLOT | S3-V-1 in voting mode commits one ballot per role after discussion | Stage3Voting.node and _read | Early, duplicate and out-of-order ballot cases in test_stage3_voting.py | Stop collection and retain the last committed state |
| S3-INV-EVIDENCE | S3-Q-1 and S3-Q-3 prohibit excluded evidence and malformed-protocol bypass | Quality adapter and _ballot | Missing, mismatched and malformed controls in quality and compatibility tests | Exclude the report and reject a citing ballot |
| S3-INV-SNAPSHOT | S3-I-1 protects the proposal, evidence and discussion snapshot | Guard and vote fingerprints | Changed provenance with malformed peer rows in test_stage3_state_integrity.py | Fail before the next model call and require matching recovery inputs |
| S3-INV-TALLY | S3-V-2 in voting mode uses valid integer maps and a unique result | validate_weights, _read and tally | Boolean, floating point, malformed map and tie controls | Reject the malformed record or tied handoff |
| S3-INV-HANDOFF | S3-H-1 always completes the guarded discussion and, in voting mode, finalization | Guard and voting handoff | Incomplete, altered final-plan and review-flag controls | Prevent the Portfolio Manager route |
| S3-INV-AUTHORITY | S3-H-1 preserves portfolio ownership of final judgment | Allowed node update shapes and graph wiring | Unexpected write-key controls in contract and interface tests | Reject the update rather than write final fields |

These are pre-manager processing invariants. They are not cryptographic authentication or a proof of investment quality. REVIEW on a contract exception is a diagnostic condition, distinct from a completed portfolio rating. The guard remains active when optional voting is disabled.

## Completed result and approval invariants

The final risk dictionary retains the original receipt and snapshot in a versioned record. The result reader rejects changed history, altered evidence and missing records. It does not reinterpret a post-manager Judge state as an unfinished risk turn.

Numerical approval requires a completed manager result, supported stock identity and explicit validated inputs. Any required review must be bound to the receipt, decision text, memory inputs, snapshot, rule and limits. Missing, stale or rejected review cannot silently become CLEARED. The approval after-state remains simulated and does not grant broker authority.
