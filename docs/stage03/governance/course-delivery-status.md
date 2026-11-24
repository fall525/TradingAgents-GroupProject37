# Stage 3 Course Delivery Responsibilities

This checklist separates the Stage 3 contribution from the team's final acceptance work. It accompanies the technical report and does not certify completion of the whole course submission.

| Course item | Stage 3 contribution | Team acceptance work |
| --- | --- | --- |
| D1 Requirements | Module requirements, schema, fit criteria and trace links | Consolidate and approve the shared registry |
| D2 Architecture | Role design, alternatives, invariants, state and permissions | Check the full architecture and hard context controls |
| D3 Coding governance | Module ownership and declared source impact | Agree permissions and maintain the shared instructions |
| D4 Verification governance | Fault cases, controls, regression and recorded checks | Review tests and the integrated change |
| D5 Supervised sessions | Actual module use records | Retain genuine plans, approvals, interventions and session evidence |
| D6 Team report | Technical contribution and author details | Combine results, decisions, limitations and individual reflections |
| D7 Repository and gates | Integrated source and additive use records | Obtain genuine required session evidence, run existing CI and retain branch protection |
| D8 Source and tests | Implemented module, deterministic tests and examples | Validate the combined project and accepted service scenarios |
| D9 Startup instruction | Module reading material and integration procedure | Maintain the shared startup scope and supervised workflow |

The shared master remains the integration baseline. Stage 3 reads analyst reports and research, owns its Trader and risk validation, and passes a completed result to Stage 4. Stage 4 owns numerical inputs, business review and any local account application. Source owners review changes to shared files.

The module exposes output-limit settings through the shared runtime. A hard limit on total model input is a separate team context-control decision. Output token settings must not be presented as an input-size guarantee.

For D5, the 18 November Trader and instrument repair transcript records human supervision in OpenCode with the required CityU model. The project AI-use log records the same identifiers. [Stage 3 annotated transcript](../../../transcripts/60580313-zhuohongcun.md) · [Project AI-use log](../../ai-use-log.yaml)

Stage 3 structural review and portfolio business review are separate. The integrated approval path uses the completed handoff, explicit snapshot, sizing rule, limits and any required bound review. The receiving application retains the full inputs and controls reviewer authority.

The functional PR targets master and is created ready for review with automatic merge disabled. The owner checks that the actual Python checks and blocking gates job ran and obtains required reviews before merge. CI workflows and governance checkers are unchanged. Test and review evidence records only actions that actually occurred.

## Governance file guide

Use the team records below for cross-stage decisions and requirement IDs. CUN Zhuohong maintains the Stage 3 detail. The owners of affected shared components review changes to their interfaces.

| Stage 3 file | What to use it for | Related team record or consumer |
| --- | --- | --- |
| [Requirements](requirements.yaml) and [schema](req-schema.json) | Validate the 18 module requirements under their `S3-*` IDs, including dependencies and source anchors. The two registries use different schemas. | [Team registry](../../req/requirements.yaml) · [Team schema](../../req/req-schema.json) · [Stage 3 checker](../../../tools/check_stage03.py) |
| [Trace matrix](trace-matrix.md) | Look up the enforcing component and offline tests by module ID. Use the team index to translate between `S3-*` and `REQ-*`. | [Stage 3 requirement index](../../architecture/trace-matrix.md#stage-3-requirement-index) |
| [Architecture blueprint](architecture-blueprint.md), [invariants](invariants.md), [memory design](memory-design.md) and [runtime policies](runtime-policy-catalog.md) | Read the Stage 3 rules for Trader, risk debate, saved receipts and recovery alongside the shared pipeline and producer contracts. | [Project blueprint](../../../architecture-blueprint.md) · [Invariant register](../../architecture/invariants.md) · [Memory design](../../architecture/memory-design.md) · [Runtime policies](../../architecture/runtime-policy-catalog.md) |
| [Stage 3 decision summary](adr-stage3.md), [candidate evaluation](evaluation-table.md) and [proposed ADR patch](003-stage3-integration-reopen.patch) | Read the options and [reopen conditions](evaluation-table.md#reopen-conditions). The patch is ready for the team to review and apply to its ADR. | [Stage 3 integration ADR](../../architecture/adr/003-stage3-integration.md) |
| [Permission model](permission-model.md) and [file manifest](file-manifest.json) | Identify role responsibilities and paths in the declared contribution. Shared-file authorization comes from the affected source owners. | [Agent entry point](../../../AGENTS.md) · [Stage 3 integration mapping](../../code-governance/structural-constraints.md#stage-3-integration-mapping) |
| [Review memo](review-memo.md) and [AI-use log template](ai-use-log.yaml) | The memo dates the preflights and repairs. The project log holds the 17 November governance entry and the subsequent Stage 3 test and repair records. | [Project review memo](../../review-memo.md) · [Project AI-use log](../../ai-use-log.yaml) |
| [Delivery manifest](delivery-manifest.json) and this course checklist | Use the manifest's hashes and results to verify the package and revisions named there. Use the D1–D9 rows above to find responsibility for the team submission. | [Stage 3 submission cover](../Stage03_Author_EN.md) · [Project report](../../../Report.md) |
