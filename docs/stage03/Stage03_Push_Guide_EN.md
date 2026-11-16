# Stage 3 Submission Procedure

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## Project layout

The full-source archive has the repository files at its root. The src, test, docs, scripts and configuration paths follow the group project layout. Local credentials, installed environments and Git metadata are excluded.

The separate submission toolkit contains an identical project tree and the publishing helper. Only the project tree is submitted to the group repository. The helper and the personal operation guide remain outside the submitted tree.

## Verify the submission

Install Python 3.14 and the official GitHub CLI. Sign in through gh auth login. Run the helper in its default check mode using the separate operation guide.

The helper validates all local project hashes and every file in the live master tree. It stops if master differs from the supplied snapshot. A later shared change requires a new comparison and validation before publication.

## Create the pull request

The explicit submit option publishes to dev/zhuohongcun and targets master. If the personal branch is absent, the helper creates it from the verified master commit. If the existing branch is an ancestor of master, it can advance to a new commit without force. This preserves the shared history without importing the extracted ZIP's local Git history.

If the personal branch exactly matches the earlier reviewed release recorded in the toolkit, the helper checks its shared history with master. It can then create a commit whose parents are the existing personal head and the verified master. Its file tree is the reviewed current project. Both histories are preserved, and the update is non-forced.

A branch that already contains the exact current project can be reused when master is its ancestor. Unknown file changes or unrelated history stop publication before any branch update. The helper rechecks the expected branch head before a non-forced update.

## Review before merging

New PRs open as drafts. A matching open PR is reused without changing its draft or ready state. Before a branch update, the helper stops if an open PR for this personal branch has automatic merge enabled. The helper does not enable automatic merge or merge the PR.

Read the changed files and the actual GitHub Actions results. The use-record policy in ADR 004 is proposed and needs project-owner acceptance. Safety-related changes require their owners' review. After the required checks and reviews pass, the maintainer can mark a draft ready and merge it using the group's normal process.
