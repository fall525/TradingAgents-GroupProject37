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

The PR's current remote CI fails the unchanged usage-record gate because
the verified cleanup session used `personal-deepseek/deepseek-v4-flash`, while
the course requires `cityu/CS5351/DeepSeek-V4-Flash`. Required CityU evidence
and source-owner approval remain pending. An assumed provider or a renamed
record cannot establish that evidence. The technical and document corrections
do not clear this requirement or authorize merging the PR.
