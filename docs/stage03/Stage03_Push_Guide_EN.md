# Stage 3 Submission Procedure

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## Project layout

The full-source archive has repository files at its root. The src, test, docs, scripts and configuration paths follow the group project layout. Local credentials, installed environments and Git metadata are excluded.

Keep the existing Git repository when updating a checkout. Source files from a ZIP do not establish the shared commit history. The separate personal operating guide provides the commands for the checked source and remains outside the submitted project.

## Verify the contribution

Compare the current master with the declared Stage 3 contribution before applying files. Keep all newer changes owned by other stages. Review shared-file differences and the staged file list before committing.

Existing shared use-log entries retain their original text, comments and formatting. Stage 3 records are appended in the same YAML list. The original repository use-record checker remains unchanged.

Run the offline suite, structural checks and existing repository gates on the committed comparison. Retain the fixed agent, model and session requirements and supply genuine designated-tool evidence. Runtime results and use-record checks are reported separately. A previous PR's checks do not establish the result for a changed commit.

## Create the pull request

Commit the reviewed changes on dev/zhuohongcun and push that branch. Create the new functional PR directly into master as ready for review after the previous withdrawn PR is closed. Keep automatic merge disabled. The Python checks and blocking gates job must actually run on the current PR commit. Keep the PR unmerged while the required evidence, shared-file scope and checks are reviewed.

## Review before merging

Read the changed files and actual GitHub Actions results. Source owners review shared changes and the genuine records required by the unchanged repository rules. The functional PR does not change CI workflows or governance checkers. After the required evidence, checks and reviews are complete, the maintainer may merge it using the group's normal process.
