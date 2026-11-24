# Stage 3 Architecture Decision

This module summary explains the design shipped in the Stage 3 package. The team ADR records the decision and its review status. [Stage 3 integration ADR](../../architecture/adr/003-stage3-integration.md)

## Decision

Keep the research and advisory portfolio interfaces, the guarded risk discussion and optional final voting. Preserve control v6, vote v4 and the portable graph layout. Strengthen the existing source checks and add an explicit completed-result approval connection.

The report producer remains the sole owner of its quality declaration, merge reducer and export key. Stage 3 uses filtered views. Blank reports and checker-failure markers cannot qualify as healthy directional evidence. The absence-only compatibility path stays distinct from malformed supplied metadata.

Store the pre-manager receipt and risk snapshot inside the existing final risk dictionary under stage3_handoff. Use a versioned record and a separate result reader. Add no top-level state channel or graph node for that record.

The approval bridge maps the Portfolio Manager's validated five-tier judgment to the existing stock engine. It requires explicit snapshots, rules and limits. Risk restrictions and changed portfolio direction need a disposition bound to the exact evidence and inputs. The bridge passes review status explicitly and never depends on the primitive's default CLEARED argument.

## Alternatives

| Alternative | Assessment |
| --- | --- |
| Infer quantity or account inputs from prose | Rejected because missing verified inputs cannot become account facts |
| Reuse the strict pre-manager reader directly after Judge | Rejected because the final manager state no longer is the original risk boundary |
| Add another top-level receipt channel | Unnecessary because a versioned nested result record preserves evidence without another graph channel |
| Treat READY or FINALIZED as approval | Rejected because processing completion does not resolve business review or account inputs |
| Preserve contracts with explicit record and approval bridge | Selected to retain the existing workflow while making completed results usable |

## Consequences

Action parsing, visible-text handling and ballot JSON are stricter without changing persisted control and vote keys. Run signatures include stage3_checks=interop-v2 to separate older pending work. Direction changes still invalidate inherited price and sizing guidance.

Shared repairs are necessary along the same path. They clear prefetch staging, bound the upstream summary, record the manager's single text fallback, classify actual SDK runtime errors, isolate CLI runs and preserve memory boundaries. The Stage 4 primitive validates direct construction and both-direction transaction limits.

The bridge result is a simulation. The Stage 4 entry can also apply an approved result to a supplied local AccountStore. No broker order or real quote adapter is supplied. Complete numerical inputs, reviewer authority and trusted evidence remain caller responsibilities.

## Verification and review

Deterministic tests and fixed-input graph and CLI checks support source review. The delivery manifest records execution results. Source owners review the architecture decision through the normal pull request process.

## Reopen conditions

The candidate evaluation lists the triggers. The accompanying patch proposes the corresponding section for the team ADR and is pending application. [Candidate evaluation](evaluation-table.md#reopen-conditions) · [Proposed ADR patch](003-stage3-integration-reopen.patch)

From the repository root, the owner can check the patch against the current ADR with

```sh
git apply --check docs/stage03/governance/003-stage3-integration-reopen.patch
```

After review, the same command without `--check` applies the section.
