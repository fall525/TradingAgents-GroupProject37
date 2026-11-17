# Stage 3 Integration Review

## Scope

The review covers the Trader, risk discussion, optional voting, quality consumer, saved receiving evidence and the explicit bridge to Stage 4 simulation. It also covers the shared quality and runtime boundaries used by that path.

The control and vote formats remain v6 and v4. The portable graph layout remains, and run signatures include stage3_checks=interop-v2. The independent receipt remains stage3.portfolio_handoff.v1. A nested stage3.portfolio_record.v1 stores the original receipt and risk snapshot after portfolio judgment without another top-level state channel.

## Boundary checks

Empty reports and checker-failure markers cannot become healthy direct evidence. Prefetch staging is cleared on all analyst exits. Visible text, every explicit action and ballot JSON are validated before commitment.

The final receiving record is revalidated from completed state and saved logs. The approval bridge requires a completed manager decision, supported stock inputs and matching quote boundary. It maps all five ratings and binds accepted review to manager text, memory context and the full numerical inputs.

Portfolio Manager text fallback records one eligible switch. SDK runtime errors keep their categories. CLI handlers and callbacks are scoped to the run, and memory record boundaries remain intact. Optional approval status counts stay separate from advisory outcome and technical fallback.

## Evidence and limits

The delivery manifest records executed regression and package checks on the integrated master source. Fixed-input checks call the actual graph and CLI paths, including saved-state replay and pending or cleared business review.

The Stage 3 bridge returns simulated approval. The Stage 4 entry can also apply an approved result to a supplied local AccountStore. It does not place broker orders. Actual reviewer authority, full input retention and provider integration remain caller responsibilities.

## Disposition

The shared use-record checker retains the original fixed agent, model and session rules. Existing log entries remain unchanged, and Stage 3 records are appended. Genuine required session evidence must accompany the contribution. The functional PR targets master and is created ready for review with automatic merge disabled. The existing Python checks and blocking gates job must run on the current commit, followed by source-owner review. The functional PR changes neither CI workflows nor governance checkers. The course delivery checklist assigns the team submission artifacts.

## Current branch preflight on 18 November 2026

The technical review compared commit `2d3f538e5a3d454ba9fb3db4ac4a8e1f55099db6`
with master `c98c015839371f4fe28c2e1085d6abe52c7306da`. It covered the
Stage 3 modules, shared runtime changes, tests, configuration and submitted
documents. No new runtime regression was confirmed. The original requirement
registry and shared use-log bytes remain unchanged prefixes, followed by the
Stage 3 additions.

A fresh isolated Python 3.14.8 environment passed dependency consistency and
the complete offline suite with both the declared development dependencies
and `requirements-py314.lock`: 2643 passed and 4 platform skips in each run.
The Windows runs enabled UTF-8 and used a temporary directory outside the
user profile. The main Word report was exported read-only through Word;
all 13 pages were visually checked, and its normalized visible text matches
the Markdown report. These local results do not establish a current Python
3.13 CI pass or completed human review.

The review reproduced two inherited Stage 4 issues on both this commit and
the current master. They require source-owner decisions outside this Stage 3
documentation correction:

| Area | Reproduced behavior | Required follow-up |
| --- | --- | --- |
| Initial local account application | An approval for 22 shares can be applied to a substituted same-identity numerical snapshot for which fresh approval permits 14. | Bind initial application to the full numerical snapshot and review the affected Stage 4 contract. |
| Concentration limit precision | A Decimal limit slightly below 0.01 can approve one share with an actual portfolio weight of 0.01. | Review precision and conservative rounding at the concentration boundary. |

The usage-record gate requires every entry to use
`cityu/CS5351/DeepSeek-V4-Flash`; the AI-use records use that identifier.
Source-owner approval remains pending. The technical and document corrections
do not by themselves authorize merging the PR.

## Local repairs after test approval on 18 November 2026

The owner requested repair of both confirmed numerical issues and explicitly approved the 40 new regression cases with the instruction "Approve tests and implement both repairs" before production changes. These local changes build on commit `6cf80b6`; no commit, push or pull-request update was performed in this repair session.

Approval input records now retain cash, shares and price alongside the eight existing snapshot fields. Account application validates all eleven fields before first application or replay. The 22-share approval is rejected against the substituted snapshot whose fresh approval permits 14 shares, even though its computed after-state matches. Missing, mistyped, empty or altered numerical bindings are rejected before ledger mutation. Valid BUY, SELL and HOLD application and saved replay remain covered. Legacy unbound approvals must not be reused.

Concentration caps now floor the exact mathematical bound rather than a rounded intermediate. An upward-rounded local estimate safely identifies zero-share cases before exact ratio construction, and common cash/price exponents are cancelled. This preserves exact boundaries without constructing an enormous denominator for a negligible limit. It changes neither public signatures nor the caller's Decimal context; other approval arithmetic retains its existing Decimal behavior.

The test-first run recorded 33 expected new failures, seven passing controls and all 2643 existing tests passing. After the repairs, a fresh isolated Python 3.14.8 environment installed with `python -m pip install -e ".[dev]"` passed the full offline suite: 2683 passed, four platform skips, 21 warnings and 108 subtests passed. Ruff and dependency consistency passed. Windows UTF-8 mode was enabled and TEMP/TMP were outside the user profile. Independent review found no actionable issue in the tests or concentration calculation; 6000 seeded numerical checks at Decimal precision 2, 6 and 28 matched an independent exact oracle.

The new AI-use records identify actual Codex execution. The unchanged course checker rejects that agent/model identity because it requires OpenCode with the designated CityU model. No record is relabelled as a different tool or provider. A legitimate course disposition and source-owner acceptance remain necessary for submission; these local runtime checks do not establish remote CI or merge approval. The earlier preflight and delivery-manifest results describe their recorded snapshots and are not regenerated package evidence for these repairs.

## Local integration with master f249cfb on 18 November 2026

PR 25 was reported conflicting after PR 22 merged the Stage 4 documents into master at `f249cfba77ba8ea3bc8b06f6643311e6a7545dc4`. A local merge from Stage 3 commit `6cf80b6` was prepared with `--no-commit`. The eight uncommitted repair files were backed up and retained in a separate Git stash before the merge. No commit, push, draft-status change or remote merge was performed.

The three content conflicts were Report.md, the central requirements registry and the central trace matrix. The report retains the confirmed Stage 3 member identity and the complete incoming Stage 4 contribution and reflection. The registry and trace matrix retain master as an exact byte prefix and append the Stage 3 entries. Because six unmerged Stage 3 aliases collided with the newly merged Stage 4 IDs, only those aliases and their Stage 3 references were remapped:

| Module requirement | Prior central alias | Integration alias |
| --- | --- | --- |
| S3-F-1 | REQ-FR-011 | REQ-FR-016 |
| S3-V-2 | REQ-FR-012 | REQ-FR-017 |
| S3-O-1 | REQ-FR-013 | REQ-FR-018 |
| S3-H-2 | REQ-FR-014 | REQ-FR-019 |
| S3-E2E-1 | REQ-FR-015 | REQ-FR-020 |
| S3-D-1 | REQ-INV-009 | REQ-INV-020 |

All upstream IDs, the remaining Stage 3 aliases and every S3 module identifier are unchanged. The merged registry has 48 unique entries with resolved dependencies: 30 upstream entries and 18 Stage 3 entries. The account and concentration source fixes and both approved test files match their pre-merge backup hashes exactly. Incoming master changed documentation only. The original upstream usage records, the Stage 3 cleanup record and the actual Codex repair records are all retained. Final local verification is recorded in the appended integration AI-use entry; remote PR conflict status cannot clear until a human commits and pushes the reviewed resolution.
