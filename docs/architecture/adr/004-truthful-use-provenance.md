# ADR 004 Truthful Use Provenance

Status: Proposed for integration review

## Context

The registered D7 requirement is a use-log update for each governed change batch. The prior implementation additionally required one fixed tool and model. That check rejected truthful records from another tool while accepting empty logs and some unreadable Git histories.

Historical Stage 3 records contain unavailable provider metadata. The schema represents those values explicitly and binds imported records to source evidence.

## Decision

Validate the actual agent and recorded provenance. Preserve inherited record values and add digest-bound evidence for imported records with declared missing metadata. Label local workspace references explicitly. Require complete record structure and coverage by new or revised records for the actual Git comparison.

Read Git changes without filename quoting or rename elision. Invalid comparison bases and malformed records fail closed. No force-success path is added.

## Consequences

The log gate validates records from multiple tools with explicit provenance. The repository owner reviews this policy change with the code. Local validation operates on the committed comparison selected by the caller.

Runtime agents, models, prompts, trading state and the five-stage interfaces are unchanged by this gate revision.
