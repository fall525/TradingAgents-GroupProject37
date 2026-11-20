# Stage 3 Master Integration

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## Baseline

This delivery combines the completed Stage 3 implementation with the supplied master export. The input identities and resulting source hashes are recorded in the delivery manifest.

Existing shared requirements and semantic evaluation records are retained. The shared CI workflow and use-record checker keep the master rules. Stage 3 retains its control, vote and receiving formats. Its source impact is listed in the contribution manifest.

## Shared interfaces

Stage 3 reads investment_plan and the original report fields. It writes trader_investment_plan, stage3_control and the optional stage3_vote. The analyst layer remains the sole quality producer. The Portfolio Manager remains the final advisory-decision writer.

The current Stage 4 account, handoff, review and memory modules remain available. Integrated graph approval validates Stage 3 and uses bound business review. graph.approve_result() returns a simulation. graph.approve_portfolio() can also apply an approved result to a supplied local AccountStore.

Stage 4 owns stock quantity, account and price inputs, and business review. Stage 3 supplies no original integer share request. Any initial-Trader quantity comparison is a benchmark calculated under a rule fixed before outcomes.

## Review and submission

The source includes Python 3.14 startup support and a blank DeepSeek configuration example. Credentials remain local.

The shared use log retains the original entries, comments and formatting. Stage 3 records are appended to its existing entries list. The original use-record checker is unchanged. Its fixed agent, model and session requirements need genuine designated-tool evidence. Runtime verification does not replace that evidence.

The submission branch is dev/zhuohongcun and the target is master. Retain the existing repository history, compare the Stage 3 contribution with the current master and check the staged file list before pushing. Source exports do not include Git history. Unknown local changes or a changed base require a fresh comparison. The functional PR targets master and is created ready for review, with automatic merge disabled. The Python checks and blocking gates job must run on its current commit. Genuine required session evidence, remote checks and source-owner reviews precede any maintainer merge.
