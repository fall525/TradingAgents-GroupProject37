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

The new AI-use records use the required OpenCode agent and designated CityU model. The shared log checker passes. Source-owner acceptance remains necessary for submission; these local runtime checks do not establish remote CI or merge approval. The earlier preflight and delivery-manifest results describe their recorded snapshots and are not regenerated package evidence for these repairs.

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

All upstream IDs, the remaining Stage 3 aliases and every S3 module identifier are unchanged. The merged registry has 48 unique entries with resolved dependencies: 30 upstream entries and 18 Stage 3 entries. The account and concentration source fixes and both approved test files match their pre-merge backup hashes exactly. Incoming master changed documentation only. The original upstream usage records, the Stage 3 cleanup record and the repair records are all retained. Final local verification is recorded in the appended integration AI-use entry; remote PR conflict status cannot clear until a human commits and pushes the reviewed resolution.

## Stage 3 repairs and project review, 18 November 2026

The review used Stage 3 head `6dfbe74` and merged team revision `ac4d691`, which includes Stage 2 PR 26 and Stage 4 PR 22. The supervisor restricted production edits to Stage 3. Both earlier numerical regressions passed at the starting commit, including rejection of the 22-share approval against a snapshot permitting 14.

| Approved Stage 3 repair | Reproduction and outcome |
|---|---|
| S3-F-1, Trader action parsing | A bulleted Sell followed by a final Buy reached READY with a Buy action. The guard now reads explicit action labels in list items and rejects conflicting or invalid declarations before committing the proposal. Matching declarations retain the original proposal text. |
| S3-A-1, stock eligibility | A stock-labelled `SUI-USDC` candidate received 27 shares and wrote a simulated purchase. The Stage 3 bridge now blocks empty normalized symbols and pairs using supported quote codes before creating a review binding or calling the sizing engine. It also recognizes compact pairs with a known crypto base, including `BTCGBP`. `BRK-B` and `0700.HK` still pass. Instrument recognition here is syntactic. |

### Open findings

These observations were reproduced offline. The location identifies the component that owns the behavior.

| Component | Observation |
|---|---|
| Stage 3 saved decision, `agents/stage3_portfolio.py` | On a completed run where the manager's Sell required review against the Trader's Buy, substituting both manager output fields from a different Buy result permitted 27 shares. The retained receipt covers the pre-manager handoff. Exact provenance of the saved manager judgment remains a caller responsibility under the current record format. |
| Stage 3 saved-state writer, `graph/trading_graph.py` | Logging a supported legacy result writes an absent `analyst_quality` field as JSON null. The Stage 3 fingerprint distinguishes those states, so reloading the log raises `ANALYST_QUALITY_CHANGED`. |
| Stage 3 quality adapter, `agents/stage3_quality.py` | A malformed informational finding with a missing or list-valued ID can leave a report eligible as the only evidence for a strict directional ballot. The Stage 1 finding schema rejects these inputs. |
| Stage 1 historical sentiment, `guardrails/ledger.py` | Historical coverage-gap strings from Yahoo, StockTwits and Reddit are classified as successful fetches. A report with all three sources unavailable entered research as evidence. |
| Stage 1 market checks and disabled mode, `guardrails/evidence.py`, `guardrails/context.py` | A reported high of 120 triggered a price-evidence error for a snapshot with high 120 and close 100. Separately, disabling guardrails still shortened a 3,000-character tool message before the model call. |
| Stage 2 historical research, `agents/research_support/research_state.py` | A February 1 dividend cut entered the shared brief for a January 9 analysis. A bare ISO date was ignored. A parenthesized date at the end of a clause could be removed while leaving the event visible. |
| Stage 2 fact checking, `agents/research_support/fact_check.py` | A report saying “RSI was not 58.5” was judged consistent with the affirmative claim. The decimal point broke the negation check. |
| Stage 4 simulated ledger and legacy handoff, `portfolio_review/account.py`, `portfolio_review/handoff.py` | `DEMO` and `demo` recorded separate 27-share purchases from the same initial version. The legacy entry also approved 27 shares with no quality metadata. Both findings remain open on the restored Stage 4 source. |
| Stage 4 cash reserve, `portfolio_review/approval.py` | At decimal precision 6, cash 99,999.99, price 100 and a 10% reserve allowed 900 shares. The exact cap is 899. |
| Programmatic completion, `graph/trading_graph.py` | A whitespace-only manager response could be recorded in memory and clear the checkpoint. The CLI classified the same response as a failed run. |
| Future review and backtesting, `portfolio_review/review.py`, `backtest.py` | A Sell before a price drop from 100 to 90 received a 0% hit rate because direction was applied twice. The backtest also omitted failures returned in `Settlement.failed`. |

### Submission evidence

The 24 approved Stage 3 regression cases produced 18 expected failures and six passing controls before implementation. After implementation, the full offline suite passed 2,707 tests on the working branch and 2,765 in the isolated integration with `ac4d691`. Each run had four Windows platform skips. Ruff, dependency consistency, exports and both requirement registries passed.

The only merge conflict identified between `6dfbe74` and `ac4d691` was `docs/ai-use-log.yaml`. A temporary combined tree retained the log entries from both parents to test the integrated source. The published PR and the personal branch were left at their existing revisions during this review.

Commit `6dfbe74` changed three earlier repair/session records from `c2ef4a3` to OpenCode/DeepSeek identifiers. The new Stage 3 records use the same required agent and model identifiers, and the fixed-identity AI-use checker passes.
