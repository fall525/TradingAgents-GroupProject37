# Stage 3 Master Integration

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## Baseline

This delivery combines the completed Stage 3 implementation with the supplied master export. The input identities and resulting source hashes are recorded in the delivery manifest.

The master versions of shared requirements, semantic evaluation records and gates are preserved. Stage 3 retains its control, vote and receiving formats. Its source impact is listed in the contribution manifest.

## Shared interfaces

Stage 3 reads investment_plan and the original report fields. It writes trader_investment_plan, stage3_control and the optional stage3_vote. The analyst layer remains the sole quality producer. The Portfolio Manager remains the final advisory-decision writer.

The current Stage 4 account, handoff, review and memory modules remain available. Integrated graph approval validates Stage 3 and uses bound business review. graph.approve_result() returns a simulation. graph.approve_portfolio() can also apply an approved result to a supplied local AccountStore.

Stage 4 owns stock quantity, account and price inputs, and business review. Stage 3 supplies no original integer share request. Any initial-Trader quantity comparison is a benchmark calculated under a rule fixed before outcomes.

## Review and submission

The source includes Python 3.14 startup support and a blank DeepSeek configuration example. Credentials remain local.

ADR 004 proposes a change to use-record validation. It requires project-owner review and must satisfy the course's evidence requirements. Historical records retain their actual identity. No other member's approval or course session is claimed for this integration.

The submission branch is dev/zhuohongcun and the target is master. The separate toolkit verifies the live master tree and the personal branch before publishing. It can create an absent branch or update an ancestor of master without force. A branch matching the earlier reviewed release recorded in the toolkit can be integrated when shared history is verified. The resulting commit retains the personal head and master as parents. The exact current project can be reused when master is its ancestor. Unknown changes or unrelated history stop publication. New PRs open as drafts, while a matching open PR keeps its review state. Before a branch update, the helper stops if an open PR for this personal branch has automatic merge enabled. Required remote checks and source-owner reviews determine merge readiness.
