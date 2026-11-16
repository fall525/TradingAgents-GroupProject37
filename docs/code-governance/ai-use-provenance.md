# Use Record Validation

## Purpose

REQ-GOV-002 requires a use-log update for each change batch that touches a governed path. This revision checks record completeness, consistency and actual tool identity.

The earlier fixed tool and model checks were project policy. ADR 004 records the revised provenance and change-coverage policy.

## Record requirements

Each record includes a unique identifier, actual agent, model and session fields, task, changed paths, verification and human review. Known metadata uses nonblank values. The human_review field records its current disposition.

Records with unavailable metadata include a specific reason and verified local provenance. An imported record is matched against its original stored values in a digest-bound evidence file. The original values are preserved below the added provenance fields. Imported evidence retains the original record identity.

A new workspace reference is labelled with session_kind workspace. It identifies the local work context. The session_kind field distinguishes it from a provider session. Exact model information that the environment does not expose stays null with an explanation and matching workspace evidence.

## Change coverage

The checker validates the Git comparison base before reading changes. Comparison failures are errors. NUL-separated filenames and disabled rename detection preserve Unicode names, deletions and moves out of governed directories.

When a governed path changes, the log must change. New or revised records must cover the governed paths in that batch. Unchanged historical records cannot cover a new change. Historical descriptions of work outside the repository remain visible but cannot serve as coverage patterns for new work.

Malformed YAML, duplicate keys, empty logs, invalid field types, unsafe evidence paths, changed evidence and uncovered paths fail validation. The checker has no skip or force-success option.

## Meaning of a pass

A pass establishes committed-record validity and change coverage under this policy. File digests check content consistency. Repository access control and the project review process govern record ownership and acceptance.
