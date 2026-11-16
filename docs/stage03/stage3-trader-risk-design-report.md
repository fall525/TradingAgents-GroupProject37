# Stage 3 Trader and Risk Implementation Report

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

| Item | Scope |
| --- | --- |
| Roles | Trader and the aggressive, conservative and neutral risk analysts |
| Inputs | Research plan, four reports, optional quality metadata and run context |
| Outputs | Trading candidate, complete risk discussion, optional finalized vote and handoff state |
| Receiver | Portfolio Manager, which retains final portfolio judgment |
| Delivery | Complete integrated source, offline tests, English documents and interfaces |

## 0 Scope and boundaries

Stage 3 turns research into a clear proposal. The three risk viewpoints then challenge that proposal. When voting is enabled, a final ballot from each role is checked and counted in ordinary code. A handoff node checks completeness and consistency before the Portfolio Manager receives the candidate.

| Role | Responsibility |
| --- | --- |
| Trader | Select Buy, Hold or Sell and explain the reason against the research |
| Aggressive analyst | Test whether the opportunity justifies taking risk |
| Conservative analyst | Examine possible loss, weak evidence and conditions that need tighter limits |
| Neutral analyst | Compare the arguments and identify unresolved issues |

All four factories retain `(llm)`. Research, proposal and risk discussion keep their existing text interfaces. Stage 3 does not place orders, write the final rating or produce account and quote snapshots.

Shared state adds only `stage3_control` and `stage3_vote`. The report producer remains the sole owner of the `analyst_quality` declaration, `_merge_analyst_quality` and analyst-subgraph export key. Stage 3 reads that channel without creating another producer.

## 1 Functional requirements

| ID | Requirement | Implementation and acceptance rule |
| --- | --- | --- |
| S3-F-1 | One clear Trader action | Proposal carries one supported action and its new message matches exactly |
| S3-D-1 | Ordered discussion with retained history | Roles speak Aggressive, Conservative and Neutral in sequence, preserving individual and combined histories |
| S3-V-1 | Voting after discussion | Every role commits one valid ballot after all configured rounds |
| S3-V-2 | Deterministic tally | Frozen positive integer weights produce one winner, while a tie blocks handoff |
| S3-Q-1 | Exclude unusable evidence | Report-level errors, identity mismatches and unsupported envelopes cannot directly support ballots |
| S3-Q-2 | Preserve uncertainty | Missing quality remains unknown and compatible directional ballots need different available report fields |
| S3-H-1 | Complete work before handoff | Enabled voting reaches FINALIZED before the guarded READY handoff |
| S3-I-1 | Reject mixed state | Changed research, proposal, discussion or quality cannot pass as the same frozen run |
| S3-R-1 | Resume committed progress | Keep committed speeches and ballots without promising exactly-once external requests |
| S3-COST-1 | No model call for finalization | Ordinary code organizes the candidate from valid ballots |

## 2 Framework design

### 2 1 Normal flow

1. Research Manager supplies a nonempty `investment_plan` and the Trader forms its initial proposal.
2. The three risk roles complete every configured round in order.
3. With voting enabled, each role submits its action, reason and evidence-field references.
4. Code validates and counts the ballots. It retains the initial proposal and forms the current candidate.
5. The handoff checks the frozen inputs, discussion, vote and review requirements before portfolio judgment.

If voting changes direction, the current candidate drops the old entry, stop and sizing guidance. The original text stays separate for comparison. A change from buying to selling cannot silently inherit the old trade conditions. Visible text blocks are parsed without stringifying metadata, and explicit action lines must all be valid and agree. Ballot JSON rejects duplicate keys.

### 2 2 Quality rules

Quality is read from `state["analyst_quality"][analyst]`. Canonical keys are market, sentiment, news and fundamentals. Status values are ok, partial, missing and unknown. Error severity belongs to `findings[].severity`.

A report-level error excludes its whole direct report. Warnings restrict its use. Missing content cannot be directional evidence. A partial or unknown report needs another usable ok report to support a directional ballot when metadata is available. Original reports and envelopes are preserved.

Under the default compatible policy, genuinely absent, null or empty quality metadata permits a directional ballot only when it cites different available report fields. Quality remains unknown and portfolio review is required. Different report fields do not establish independent underlying sources. Strict policy requires normal quality support.

Each model context receives one local quality summary. Stage 3 does not append the upstream summary again. Programmatic checks govern direct report availability and declared references. They do not independently verify every natural-language claim.

### 2 3 Failures and recovery

Empty replies, wrong order, overwritten histories, invalid or duplicate ballots, ties and inconsistent review flags prevent a successful handoff. They do not become a fabricated Hold.

The shared structured-output helper remains in use. Explicitly unsupported capability, an empty result and recognized format failures may switch to text once and record that switch. Timeout, authentication, rate-limit, network and unknown runtime failures propagate. A terminal exception keeps its original type and object. REVIEW on `Stage3ContractError` is a diagnostic marker, not a normally completed rating.

Stage 3 adds no independent analyst isolation layer, timeout thread or whole-stage retry. The baseline supplies per-request timeouts, shared fallback recording, CLI audit and statistics. A request timeout is not a total graph deadline. Missing usage measurements remain missing rather than becoming invented cost values.

The Portfolio Manager records its local structured-to-text switch once. An optional portfolio_approval audit block summarizes separate numerical approval statuses without treating business review as technical fallback.

## 3 Development interfaces

### 3 1 Upstream inputs

| Field | Constraint | Stage 3 treatment |
| --- | --- | --- |
| `investment_plan` | Nonempty text in the existing research format | Preserve as research basis without forcing its rating onto the Trader |
| `company_of_interest`, `trade_date` | Nonempty strings | Freeze instrument and analysis boundary |
| Four report fields | Strings that may be empty | Filter direct evidence and retain original text |
| `asset_type`, `instrument_context` | Valid run context when supplied | Preserve the original values |
| `portfolio_context` | Optional text | Treat missing account context as unknown |
| `analyst_quality` | Optional producer-owned envelopes | Read only, without another state declaration |
| `investment_debate_state` | Research-owned dictionary | Preserve without an extra verification-object dependency |

The existing opt-in research validation can repair content within its bounded call budget. If no usable plan remains, it supplies an explanatory procedural Hold. That is valid upstream text, while the Trader still makes its own decision. Runtime exceptions remain separate from content failures.

### 3 2 Stage 3 state

| State | Contents | Update rule |
| --- | --- | --- |
| `stage3_control` | Version, progress, action, role order and consistency digests | Return a complete updated copy after valid work |
| `stage3_vote` | Initial proposal, policy, weights, ballots, tally, outcome and review flag | Collect sequentially and finalize in code |
| `risk_debate_state` | Role histories, current replies, combined history and count | Append in order and return the complete dictionary |
| `trader_investment_plan` | Current advisory candidate | Written by the initial Trader and valid finalization |

Formats remain `stage3.control.v6` and `stage3.vote.v4`. The graph layout is `stage3=portable-state-v6`, which distinguishes incompatible pending checkpoints.

### 3 3 Portfolio receiving boundary

| Delivered content | Required condition | Downstream use |
| --- | --- | --- |
| Current candidate and risk history | Nonempty and consistent | Portfolio judgment |
| `stage3_control.status` | READY | Stage 3 processing complete |
| `stage3_vote.status` | FINALIZED with voting enabled | Ballot collection and finalization complete |
| `requires_portfolio_review` | Read explicitly | Resolve direction-change or quality restrictions |
| `initial_trader_plan` | Retained separately in voting mode | Distinguish initial and risk-adjusted proposals |
| Original quality and research | Preserved | Explain limitations and decision basis |

`read_stage3_portfolio_handoff()` requires an already committed READY handoff. It validates voting against the saved configuration and returns review requirements in both modes. With voting disabled, every non-None vote record is rejected.

A direct caller first merges the handoff node's control update into complete state, then reads the independent receipt. The manager still receives full state, not the receipt alone. Its wrapper stores the original receipt and risk snapshot in the final risk dictionary. The completed-result reader validates that record after the manager returns or after saved-state reload.

Stage 4 calculates quantity, as declared by `quantity_owner="stage4"`. Free-text sizing is not an integer share request. The receiving application calculates any original-direction comparison separately under a sizing rule frozen before outcomes. The returned reference quantity belongs to the current Portfolio Manager direction. Direction changes require recalculation.

The Stage 3 bridge connects the completed result to Stage 4 through graph.approve_result(). It validates manager direction, explicit inputs and the bound review. Missing or invalid account and quote inputs are blocked. Pending review has no approved quantity. graph.approve_portfolio() uses the same validation and can also apply an approved result to a supplied local AccountStore. Neither route sends a broker order.

## 4 Source impact and integration

| File | Responsibility | Integration point |
| --- | --- | --- |
| `agents/stage3_guard.py` | Input, speech and handoff checks | Retain the completed Stage 3 module |
| `agents/stage3_quality.py` | Read-only quality consumption | No duplicate quality producer or reducer |
| `agents/stage3_voting.py` | Ballot collection, tally, finalization and review validation | Preserve shared helper signatures |
| `agents/stage3_portfolio.py` | Read committed receiving evidence and validate manager entry | No quantity or execution grant |
| Trader and risk factories | Use filtered evidence views | Preserve signatures and output shapes |
| `agents/state.py` | Two Stage 3 state channels | Keep all other module fields and imports |
| `graph/setup.py` | Wrappers and handoff routing | Preserve the analyst export whitelist |
| `graph/trading_graph.py` | Settings, layout identity and completed-state logs | Preserve public graph entry points |
| `default_config.py` | Voting and evidence settings | Keep shared timeout and retry settings |
| `test/offline/test_stage3_*.py` | Regression and interface cases | Collected by the existing shared CI |

Source paths in this table are relative to `src/tradingagents`. The full-source tree is integrated with the supplied master snapshot. The shared workflow collects the offline tests. Source owners review the shared changes, including the use-record policy proposal in ADR 004.

## 5 Verification and acceptance

Checks cover actual factories, graph routing, structured and text output, quality handling, discussion depth, one committed ballot per role, ties, changed direction, review flags, checkpoints, callbacks and shared configuration. The supplied project contains the real quality producer. Fault-injection fixtures support isolated checks, while joint acceptance uses the actual modules.

The validation report describes coverage on the integrated master source. `docs/stage03/governance/delivery-manifest.json` records the executed checks, source hashes and results. Actual PR checks and source-owner review determine merge readiness.

## 6 Delivery and use

The full-source archive contains the repository source, tests, configuration templates and English Stage 3 documents. The Markdown and Word specifications describe the same implementation. The contribution manifest lists the Stage 3 files and shared changes. Personal operating instructions remain outside the submitted project.

The separate submission toolkit publishes to `dev/zhuohongcun` and targets `master`. It verifies the live master and the personal branch. An absent branch can be created, and an ancestor of master can be advanced without force. An exact match to the earlier reviewed release recorded in the toolkit can be integrated after shared history is verified. The new commit retains both branch heads as parents. The exact current project can be reused when master is its ancestor. Unknown changes or unrelated history stop publication. A new PR opens as a draft, while a matching open PR keeps its review state. Before a branch update, the helper stops if an open PR for this personal branch has automatic merge enabled. Final voting is enabled through `TRADINGAGENTS_STAGE3_VOTING_ENABLED=true`.

The owner reviews the changed files and the PR checks before requesting merge. ADR 004 is a use-record policy proposal, and acceptance also depends on the course evidence requirements. The module checklist assigns supporting team artifacts and reviews without claiming they are already complete.
