# Stage 3 Trader and Risk Analysts

Implementation and Interface Specification

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## 1 Purpose and scope

Stage 3 turns a research plan into a trading proposal, examines that proposal from three risk viewpoints and passes a completed advisory result to the Portfolio Manager. The Trader proposes Buy, Hold or Sell. The aggressive, conservative and neutral analysts explain the opportunity, possible loss and balance of evidence. Optional final voting records their conclusions after the discussion.

Ordinary program code checks speaking order, complete replies, preserved history, evidence availability and consistent state. The model supplies judgments within those boundaries. Completion of Stage 3 does not authorize an order. The Portfolio Manager continues to own the final rating and final decision.

The implementation is integrated with the supplied master snapshot. It keeps the research interface and the Stage 3 control and vote formats. The full-source archive follows the repository layout. The Stage 3 approval bridge returns a simulated result. The Stage 4 entry can also save an approved result to a supplied local AccountStore. Neither path places a broker order.

## 2 The process in everyday language

The research team gives the Trader a written assessment. The Trader turns it into a clear proposal and explains the reason. The aggressive analyst asks whether the opportunity justifies taking risk. The conservative analyst asks what could go wrong and which evidence is weak. The neutral analyst compares both arguments rather than averaging them automatically.

The three analysts speak in a fixed sequence for the configured discussion depth. They see earlier arguments, so later responses can address points already raised. Once discussion ends, the enabled voting route asks each analyst for one final view. A small counting function calculates the result using fixed role weights. A tie stops the handoff for review.

Before passing the proposal onward, a handoff check verifies that the work is complete and still refers to the same research and reports. The original receiving evidence is retained after the Portfolio Manager adds its judgment. A separate approval call then checks supplied account and price inputs. It pauses when required review is unresolved. This process cannot prove that an investment will succeed or infer a missing account balance from convincing prose.

## 3 Responsibilities and ownership

| Component | Responsibility | Boundary |
| --- | --- | --- |
| Trader | Produce an explicit action and supporting proposal | Does not write the final portfolio decision |
| Aggressive Analyst | Examine potential upside and justified risk taking | Uses supplied evidence and discussion |
| Conservative Analyst | Examine downside, weak evidence and restrictions | Does not create an automatic veto |
| Neutral Analyst | Compare competing arguments and remaining uncertainty | Does not mechanically average actions |
| Stage 3 control and voting code | Validate updates, collect ballots and count results | Makes no market or broker request |
| Report producer | Produce reports and optional quality envelopes | Owns the quality channel and its reducer |
| Research Manager | Supply the research plan | Stage 3 does not require its internal research records |
| Portfolio Manager | Review the proposal and produce final judgment | Its rating remains advisory |
| Approval bridge and Stage 4 engine | Validate completed evidence and calculate simulated quantity | Require explicit snapshots, limits and any accepted business review |

Stage 3 adds only `stage3_control` and `stage3_vote` to the shared state declaration. The report producer remains the sole owner of `analyst_quality`, `_merge_analyst_quality` and the analyst export key. The completed Portfolio Manager result stores a receiving record inside the existing risk dictionary. It adds no top-level state channel or graph node. Existing shared configuration is preserved.

## 4 Upstream interface

### 4 1 Required inputs

The interface is the LangGraph shared state, with no additional HTTP service. The normal graph initializer supplies the report and risk fields before research begins.

| Field | Type and presence | Stage 3 use |
| --- | --- | --- |
| `company_of_interest` | Nonempty string | Bind the run to the selected instrument |
| `trade_date` | Nonempty string | Bind the analysis boundary without changing it |
| `investment_plan` | Nonempty string | Read the Research Manager's plan |
| `market_report` | String, may be empty | Technical evidence for the Trader and risk discussion |
| `sentiment_report` | String, may be empty | Sentiment evidence for the risk discussion |
| `news_report` | String, may be empty | News evidence for the risk discussion |
| `fundamentals_report` | String, may be empty | Fundamental evidence for the risk discussion |
| `risk_debate_state` | Complete initial risk dictionary | Start with empty text fields and a zero count |
| `asset_type` | Optional string | Preserve stock or crypto context |
| `instrument_context` | Optional string | Preserve upstream instrument identity |
| `portfolio_context` | Optional string | Preserve caller-supplied account context |
| `analyst_quality` | Optional dictionary | Read producer-supplied quality without rewriting it |
| `investment_debate_state` | Optional carried research dictionary | Preserve as upstream-owned state |

An empty report is different from a missing field. Required report fields must be strings, including when no report was selected. Stage 3 validates and fingerprints the research plan, reports, run identity and the listed optional context strings. The research-debate dictionary is carried upstream state, outside those checks. A missing portfolio context means that the account is unknown. It does not imply an empty account or sufficient cash.

`investment_plan` retains the existing rendered Recommendation, Rationale and Strategic Actions sections. Research uses the five-tier rating vocabulary. Trader output retains the three transaction actions. Overweight normally corresponds to increasing exposure and Underweight to reducing exposure, with the actual decision still made by the Trader.

With `research_enabled` enabled, the supplied Research Manager validates its output and may repair content within its bounded call budget. If the budget ends without a usable plan, it returns an explanatory procedural Hold. Runtime failures propagate instead of becoming Hold. Stage 3 preserves the plan and does not require the Trader to copy its rating. The manager returns only `investment_plan` and `investment_debate_state`. No additional research-verification channel is declared, parsed, frozen or logged by Stage 3.

### 4 2 Quality envelope

The canonical quality keys are `market`, `sentiment`, `news` and `fundamentals`. The graph selection name `social` maps to the sentiment report, while the quality key remains `sentiment`.

| Envelope field | Expected form | Consumer behavior |
| --- | --- | --- |
| `schema_version` | Schema string `1.0` | Unsupported interpretation becomes unknown |
| `analyst` | Canonical analyst name | Must match the report being consumed |
| `symbol`, `trade_date` | Run identity strings | Must match the current shared state |
| `report_md` | Exact report string | Must match the corresponding stored report |
| `status` | ok, partial, missing or unknown | Read declared data quality |
| `findings` | List with info, warn or error severity | Apply the report-level restriction |
| `coverage`, `provenance` | Producer-owned source information | Preserve for traceability |
| `claims`, `metrics`, `generated_at` | Producer-owned supplementary values | Retain without claiming independent validation |

There is no `status=error`. An error is read from `findings[].severity`. The agreed report-level error findings exclude the corresponding whole report from direct Stage 3 evidence. A warning narrows an otherwise ok report to partial use. The original envelope and report remain unchanged in shared state. Matching the analysis boundary binds snapshot identity. It does not prove that every underlying fact was available at that boundary. Event-time validity and source timestamps remain upstream responsibilities.

Malformed consumed fields, unsupported schemas and identity mismatches yield unknown quality and exclude the affected direct report. Empty or whitespace-only report text is missing even when its envelope says ok. A `CHECK-ERROR` finding excludes direct evidence and otherwise produces unknown quality. Missing content, error-severity findings and a declared missing status take precedence and remain missing. Original producer records remain unchanged. A genuinely absent, null or empty dictionary permits the compatibility policy. Supplied malformed metadata does not qualify for that path.

## 5 Evidence use and limits

The quality adapter supplies filtered report views to the Trader and risk roles. Excluded nonempty reports receive an unavailable marker. Empty reports remain unavailable empty text. Partial or unknown evidence carries a restriction. Stage 3 adds one local quality summary per context rather than also appending the upstream renderer. The upstream summary has a separate conservative ceiling of 300 UTF-8 bytes. Analyst prefetch records are cleared on every exit, including exceptions, so a later run does not inherit stale source outcomes.

The Trader continues to read the research plan and technical report directly. Risk discussion and final ballots receive all four report views. Quality restrictions also apply to claims repeated in the research plan or earlier discussion. The code does not independently verify every natural-language claim repeated there.

| Situation | Directional ballot rule | Resulting limitation |
| --- | --- | --- |
| Available ok report | May support Buy or Sell | Quality does not prove profitability |
| Cited partial or unknown report with supplied metadata | Needs a separate available ok report | Cross-report support remains a model judgment |
| Missing or excluded report | Cannot be cited as usable evidence | Original text is retained for diagnosis |
| Quality channel genuinely absent under compatible policy | Buy or Sell needs different available report fields | Evidence stays unverified and requires portfolio review |
| Absent quality under strict policy | A directional ballot lacks the required ok support | The ballot is rejected |
| Considered Hold | May explain insufficient evidence | Cannot represent an invented recovery result |

The compatibility rule requires at least two different available report fields. Different fields do not prove independent underlying sources. The research plan alone does not satisfy that requirement. Evidence field validation checks availability and declared quality, rather than proving that a cited paragraph logically supports the action.

Defensive recognition of explicit no-data or failure markers remains supported for older inputs. Stage 3 does not implement analyst exception isolation, create runtime failure reports or produce removed failure-finding categories. Terminal analyst exceptions continue through the caller's failure path.

## 6 Execution and configuration

### 6 1 Discussion and voting

The Research Manager supplies the plan and the Trader forms its initial proposal once. The risk discussion then repeats Aggressive Analyst, Conservative Analyst and Neutral Analyst for the configured rounds. Each risk node appends only its own new speech, updates its latest response and increments the shared count. Previous speeches remain intact.

The comparison route runs the complete guarded discussion and then the handoff. The enabled voting route adds Aggressive Vote, Conservative Vote, Neutral Vote and Trader Vote Finalize before that handoff. Each role successfully commits one ballot after all debate rounds. Votes are not counted once per discussion round.

The finalizer makes no model request. Enabling ballots adds model requests, so this alone does not prove a net token or cost saving. A cost comparison requires paired observed runs. It sums configured positive integer weights by action. A unique highest score wins. A tie raises `VOTE_TIE` and prevents the Portfolio Manager node from running. It does not manufacture Hold.

### 6 2 Configuration surface

| Setting | Meaning | Constraint |
| --- | --- | --- |
| `stage3_voting_enabled` | Enable final ballots | Boolean, disabled by default for comparison |
| `stage3_vote_weights` | Fixed role weights | All three roles with positive integer values, or default equal weights |
| `stage3_evidence_policy` | compatible or strict | Frozen for the run and included in checkpoint settings |
| `max_risk_discuss_rounds` | Complete discussion depth | Positive integer |
| `TRADINGAGENTS_STAGE3_VOTING_ENABLED` | Environment override | Enable the voting route for the Stage 3 demonstration |
| `TRADINGAGENTS_STAGE3_EVIDENCE_POLICY` | Environment override | Choose the documented evidence policy |

Request retries, model output limits and provider timeout belong to shared runtime configuration. The supplied baseline implements `llm_timeout_seconds`, environment validation and factory forwarding. Its timeout is a per-request limit rather than a total Graph deadline. Stage 3 retains these settings and adds no independent retry loop, timer thread or timeout default. The shared application retry budget applies only to approved idempotent Data Router reads, not to ordinary Stage 3 calls.

## 7 Internal interfaces

### 7 1 Existing node factories

| Factory | Input | Returned update |
| --- | --- | --- |
| `create_trader(llm)` | Shared state | `messages`, `trader_investment_plan` |
| `create_aggressive_debator(llm)` | Shared state | `risk_debate_state` |
| `create_conservative_debator(llm)` | Shared state | `risk_debate_state` |
| `create_neutral_debator(llm)` | Shared state | `risk_debate_state` |

The factories retain their existing signatures. The wrappers add control updates around the returned node callables. They give each node an isolated copy of the incoming state and validate the complete update before committing it. Provider exceptions are not converted into fabricated proposals or speeches.

The Trader adds one message whose content matches the proposal exactly. It does not return the entire existing message list. Risk nodes return the full risk dictionary because ordinary nested dictionaries do not merge themselves automatically.

### 7 2 Trader proposal

| Field | Type | Meaning |
| --- | --- | --- |
| `action` | Buy, Hold or Sell | One explicit transaction direction |
| `reasoning` | String | Explanation against the supplied research and evidence |
| `entry_price` | Optional numeric value | Advisory absolute price when supported |
| `stop_loss` | Optional numeric value | Advisory price level when supported |
| `position_sizing` | Optional string | Sizing guidance without an executable share-count guarantee |

The existing renderer produces `trader_investment_plan`. The guard checks every explicit Action and final-proposal line. Each must contain a supported action, and they must agree. Bold labels are supported with the colon inside or outside the emphasis. The parser does not search arbitrary reasoning for an action keyword. Visible text blocks are read as text without converting tool or reasoning metadata into prose. Blank replies are rejected. Optional model price fields do not become verified quotes merely because they pass the schema.

### 7 3 Risk dictionary

| Nested field | Type | Update rule |
| --- | --- | --- |
| `aggressive_history` | String | Append the aggressive speech |
| `conservative_history` | String | Append the conservative speech |
| `neutral_history` | String | Append the neutral speech |
| `history` | String | Append every valid speech in order |
| `latest_speaker` | String | Current canonical role |
| `current_aggressive_response` | String | Latest aggressive response |
| `current_conservative_response` | String | Latest conservative response |
| `current_neutral_response` | String | Latest neutral response |
| `count` | Integer | Number of successfully committed speeches |

The guarded pre-manager risk dictionary requires exactly these nine fields. Speech prefixes remain compatible with the existing router and display. A missing role, empty response, unexpected speaker, overwritten history or incomplete count prevents handoff. The Portfolio Manager then updates its speaker marker, and the receiving wrapper can add the saved handoff record.

### 7 4 Control dictionary

| Nested field | Type | Meaning |
| --- | --- | --- |
| `contract_version` | String | `stage3.control.v6` |
| `status` | IN_PROGRESS or READY | Processing state |
| `round_limit` | Integer | Configured complete risk rounds |
| `trader_action` | Action string | Current Stage 3 proposal action |
| `turn_roles` | List of strings | Successfully committed speech sequence |
| `input_fingerprint` | String | Digest of protected research and run context |
| `proposal_fingerprint` | String | Digest of the current proposal |
| `risk_fingerprint` | String | Digest of the complete risk dictionary |
| `quality_fingerprint` | String | Digest of original quality metadata |
| `quality_status` | Dictionary | Effective per-report quality |

The guard checks these values before each risk turn and the final handoff. Fingerprints detect inconsistent snapshots and accidental changes. They are not authorization signatures and do not make an untrusted state store secure. When one envelope is malformed, its unknown marker does not erase the serializable metadata of other reports. A provenance change in an available report still stops the next guarded step.

### 7 5 Vote dictionary

| Nested field | Type | Meaning |
| --- | --- | --- |
| `contract_version` | String | `stage3.vote.v4` |
| `status` | COLLECTING or FINALIZED | Ballot processing state |
| `evidence_policy`, `evidence_mode` | Strings | Selected policy and metadata availability |
| `weights` | Dictionary | Frozen positive role weights |
| `ballots` | Dictionary | One committed action, reasoning and evidence list per role |
| `initial_trader_plan` | String | Original proposal retained separately |
| `basis_fingerprint` | String | Research, proposal and completed discussion basis |
| `scores`, `winner` | Dictionary and optional string | Deterministic result |
| `requires_portfolio_review` | Boolean | Changed direction or incomplete effective quality |
| `final_plan_fingerprint` | String | Digest of the final Stage 3 proposal |
| `seal` | String | Consistency digest for the vote snapshot |

Each ballot uses `action`, `reasoning` and `evidence_fields`. Unknown properties, unsupported actions, blank reasons and invalid references are rejected. Text fallback accepts one JSON object, optionally inside a complete JSON fence. Duplicate object keys are rejected. Supported visible text fragments are combined before parsing. The final handoff recomputes scores, action and review requirements. Stored weights require exact positive integers. Scores require every supported action and exact nonnegative integers. Boolean and floating point values are rejected.

## 8 Downstream interface and execution boundary

### 8 1 Fields delivered

| Existing field | Stage 3 guarantee | Downstream responsibility |
| --- | --- | --- |
| `trader_investment_plan` | Nonempty candidate proposal with an explicit action | Assess the candidate in the portfolio context |
| `risk_debate_state` | Complete ordered discussion | Consider all risk viewpoints |
| `investment_plan` and original reports | Preserved upstream text | Retain the source basis |
| `stage3_control` | Valid handoff reaches READY | Validate before direct manager calls |
| `stage3_vote` | FINALIZED when voting is enabled | Inspect result, original plan and review flag |
| `analyst_quality` | Preserved when supplied through the producer channel | Explain evidence limitations |
| `final_trade_decision`, `final_rating` | Not written by Stage 3 | Written by the Portfolio Manager |

The normal graph places `Stage 3 Handoff` before the Portfolio Manager and sets `preserve_handoff=True` on its receiving wrapper. `read_stage3_portfolio_handoff()` validates committed pre-manager state with the saved settings. The wrapper retains the receipt and risk snapshot, checks protected inputs after judgment and stores `stage3.portfolio_record.v1` under `risk_debate_state["stage3_handoff"]`. Direct wrappers must also enable this option to retain a completed record. Its default is entry validation only. The record is not injected into model context.

The original reader remains a pre-manager interface. `read_stage3_result_handoff()` reads a completed result or saved full-state log. It revalidates the retained snapshot and receipt instead of treating the manager's Judge marker as an unfinished risk turn. Missing or altered records fail validation. The result record adds neither a top-level state field nor another graph node.

READY means that Stage 3 processing is complete. FINALIZED means that ballot collection and finalization are complete. Neither means that the proposal is approved for execution.

### 8 2 Review conditions

| Handoff case | Advisory continuation | Execution treatment |
| --- | --- | --- |
| Unchanged action with healthy evidence | Portfolio Manager may assess the candidate | Still requires verified sizing, account and price inputs |
| Changed action | Retain the initial proposal and mark portfolio review | Recalculate any old sizing and price guidance |
| Unknown, partial or missing effective quality | State the limitations and require portfolio review | Resolve the restriction before any approval |
| Voting disabled | Pass the complete discussion through the guard | Inspect effective quality in the control dictionary |
| Tie, invalid ballot or inconsistent snapshot | No successful handoff | Stop and investigate the reported code |

The Portfolio Manager continues to produce its own five-tier advisory judgment. The separate approval bridge connects a completed graph result to the existing Stage 4 engine. It maps Buy and Overweight to BUY, Hold to HOLD, and Underweight and Sell to SELL. A missing, unsupported or conflicting manager rating does not become approval. Risk-vote direction changes, restricted quality and a manager direction different from the candidate require business review. Continued model discussion does not clear that requirement.

### 8 3 Quantity account and market data

The receipt explicitly declares `quantity_owner="stage4"`, `original_quantity_available=False` and `execution_authorized=False`. Stage 3 does not provide an integer share request, parse sizing prose into shares or turn missing quantity into zero. Verified account and market snapshots are also not Stage 3 outputs.

Stage 4 calculates simulated quantity from explicit `AccountSnapshot`, `BaselineRule` and `ApprovalLimits` values. The bridge supports the stock integer-share engine only. It checks finite amounts, exact integer fields, a matching normalized symbol, supported stock identity and the quote boundary. An intraday quote must include a timezone and match the analysis date after UTC conversion. Future or invalid boundaries are rejected. Missing inputs return blocked approval without a fabricated quantity.

The returned `reference_quantity` uses the current Portfolio Manager direction before additional limits. A comparison with the initial Trader direction uses a separate sizing rule fixed before outcomes. That benchmark is not a real Trader share request. The caller retains the complete snapshot, rule and limits. AccountStore can save the approved simulated account change, but its ledger does not replace those full input records.

If voting changes direction, old entry, stop and sizing guidance is removed from the candidate. It remains only in `stage3_vote.initial_trader_plan` for comparison. A buy quantity must not silently become a sell quantity. Future reviews must distinguish the initial textual proposal, the risk-adjusted candidate and an independently approved executable decision.

### 8 4 Completed result and approval calls

`TradingAgentsGraph.read_stage3_handoff(final_state)` validates the saved receiving evidence. `TradingAgentsGraph.approve_result()` then checks a completed manager result with explicit snapshot, rule, limits and optional review. It returns `Stage3ApprovalOutcome` without changing the advisory rating or saving an account. Its `portfolio_action` is the requested direction. A valid zero-share result is approved as HOLD with unchanged account values. `to_dict()` preserves decimals as strings.

A business review uses `PortfolioReviewResolution` with status, binding, reviewer and reason. `TradingAgentsGraph.stage3_review_binding()` identifies the exact evidence the reviewer must assess. The binding covers the receipt, manager rating and decision text, supplied past context and memory note, full snapshot, sizing rule and limits. A cleared record must match that binding. Pending review stays review-required, a rejected review is blocked, and changed inputs invalidate the old disposition. These digests detect stale or mixed records. They do not authenticate an untrusted caller that replaces all state and evidence together.

The bridge passes an explicit review status to Stage 4. Clean evidence with unchanged direction can use NOT_REQUIRED without a review record. Risk restrictions and changed direction require a matching accepted disposition. The receipt keeps `execution_authorized=False`.

`TradingAgentsGraph.approve_portfolio()` uses the same strict Stage 3 validation and bound review, then returns the Stage 4 outcome. An optional `account_store` applies an approved result to the local simulated ledger with duplicate and version checks. A plain CLEARED string cannot clear an integrated Stage 3 restriction. Direct Stage 4 callers supply trusted `stage3_config` separately from the state.

Stage 4 also supplies `FutureRunReview` and `TradingAgentsGraph.record_future_review()`. They classify a reviewed outcome and pass it to the existing memory log. The current review helper does not calculate a separate initial-Trader quantity benchmark or benchmark-relative alpha. Those comparisons need their own frozen inputs and calculation.

## 9 Failure handling

| Condition or code group | Behavior | Observable result |
| --- | --- | --- |
| Invalid or empty required input | Reject before calling the node | `Stage3ContractError` with actor and code |
| Invalid Trader action or message | Do not commit the proposal | No successful Stage 3 handoff |
| Wrong role, count or history update | Do not commit the speech | Last valid state remains the recovery basis |
| Changed evidence or quality | Reject the mixed snapshot | Fingerprint error |
| Invalid or repeated ballot | Do not commit another ballot | Ballot error |
| Tied score | Stop before Portfolio Manager | `VOTE_TIE` |
| Changed review flag | Reject inconsistent final state | `VOTE_REVIEW_FLAG_CHANGED` |
| Terminal timeout, authentication or provider exception | Preserve exception type and identity | Caller handles the failed run |

`Stage3ContractError.status` is REVIEW as a diagnostic marker. The exception still escapes the graph. It is different from a normally completed Portfolio Manager result whose rating is REVIEW. The basic audit layer must classify an escaping exception as failed rather than assuming that the diagnostic marker represents a completed review result.

Stage 3 preserves the supplied shared structured-output helper. Explicit unsupported capability, an empty structured result or a recognized schema or output-parser failure can select text fallback. The helper records that technical switch once. Timeout, authentication, rate-limit, network, provider-unavailable and unknown runtime failures propagate without a text attempt. Renderer and terminal text failures also propagate. Failed requests do not become a successful trading decision.

There is no recursive regeneration of the full stage. A failed model request does not become a Hold ballot. The explicit guard and ballot checks remain active after a successful text fallback.

## 10 Checkpoints logging and audit compatibility

Successful graph nodes can be saved by the existing checkpoint mechanism. A restart may continue from the last committed node. Already committed speeches and ballots remain in state. An external request that failed before its node committed can be repeated, so the implementation does not promise exactly-once model calls.

The graph layout marker remains `stage3=portable-state-v6`, with `stage3_checks=interop-v2` in run identity. A changed signature selects a different checkpoint thread and starts fresh. Matching pending work can resume. Successful graph and CLI runs automatically clear their completed-run checkpoint. Saved logs and review records follow the application retention policy.

The completed-state log retains `stage3_control`, `stage3_vote`, available `analyst_quality` and the nested receiving record. The saved result reader therefore works after JSON reload. No research-verification channel is added. A failure before completion uses the caller's exception path rather than a fabricated completed result.

Common callbacks continue to observe model calls and provider-supplied usage metadata. The supplied shared statistics expose audit snapshots and usage coverage. Stage 3 does not manufacture missing usage or derive complete cost claims from an absent measurement.

The CLI owns `AuditSession`. Logging handlers and model callbacks are scoped to one run and restored after success or failure. The optional `portfolio_approval` block counts returned approved, review-required and blocked outcomes emitted inside that scope. Contract errors raised before an outcome use the technical failure path. Advisory ratings stay separate. A direct Python call does not create a CLI audit file.

The Portfolio Manager's local structured-to-text branch now records one eligible fallback immediately before the text call. It preserves its existing fields, rating parsing and exception path. Real SDK timeout, authentication, rate-limit and network failures keep their runtime classification rather than entering parse recovery. Memory records also preserve entry boundaries and settlement state, so model text cannot create an extra settled lesson or hide a later genuine decision.

## 11 Source layout

| File | Role | Integration note |
| --- | --- | --- |
| `agents/stage3_guard.py` | Input, speech and handoff checks | No model or network client |
| `agents/stage3_quality.py` | Read-only evidence consumer | No quality producer, reducer or upstream import dependency |
| `agents/stage3_voting.py` | Ballot schema, collection, tally and finalization | Existing shared model helper retained |
| `agents/stage3_portfolio.py` | Preserve and validate pre-manager and completed-result receiving evidence | Nested record, no new shared channel |
| `agents/stage3_text.py` | Read supported visible text blocks | No metadata stringification |
| `agents/stage3_approval.py` | Bind completed judgment, review and supplied inputs to Stage 4 approval | Simulation only, no account write |
| `agents/trader/trader.py` | Trader evidence view | Factory signature preserved |
| `agents/risk_mgmt/*_debator.py` | Risk evidence views | Factory signatures preserved |
| `agents/state.py` | Add the two Stage 3 channels | Preserve fields owned by other modules |
| `graph/setup.py` | Wrap nodes and route through handoff | Preserve the producer-owned analyst export change |
| `graph/trading_graph.py` | Pass configuration, version layout and save completed state | Preserve existing graph entry points |
| `default_config.py` | Declare only Stage 3 settings | Merge independently added runtime settings |
| `test/offline/test_stage3_*.py` | Deterministic regression and interface tests | Automatically collected by shared CI |
| `tools/check_stage03.py` | Owned registry and structural checks | Run with the full offline suite |
| Shared quality, portfolio and runtime modules | Repair the boundaries used by Stage 3 | Keep public ownership and require source review |

Paths in the first rows are relative to `src/tradingagents`. The integrated tree retains the master layout, shared CI and license. The contribution manifest lists the Stage 3 files and reviewed changes to shared modules.

## 12 Verification and acceptance

Validation compares the supplied master snapshot with the integrated project. The Stage 3 tests exercise actual factories, graph routing, structured and text replies, discussion depth, voting, evidence checks, checkpoint recovery and shared configuration. Fault cases run beside valid controls.

The supplied snapshot includes the quality producer, reducer and export boundary. Producer-contract fixtures cover fault injection, while joint graph checks exercise the actual modules. This delivery uses that producer with the lifecycle and summary repairs described above.

The validation report describes the test coverage. `docs/stage03/governance/delivery-manifest.json` records the executed checks, source hashes, results, warnings and package checks. Fixed-input graph and CLI checks exercise actual modules, saved result reload, review binding and numerical approval. `End_to_End_Review_EN.md` records the cross-stage boundaries and their verification methods.

```bash
python -m pip install -e '.[dev]'
python tools/check_stage03.py
python -m ruff check .
python -m pytest test/offline
tradingagents --help
git diff --check
```

For the enabled route, set the documented voting environment variable before starting the existing CLI. Review the final candidate, retained initial proposal, quality mode and review flag. A comparison with voting disabled still uses the Stage 3 guard and is not an untouched financial-performance baseline.

## 13 Integration and submission

The full-source ZIP contains the repository files, configuration templates, tests and English Stage 3 documents. Keep the existing Git repository when updating a local checkout. Compare the declared contribution with the current master before committing. Local credentials and installed environments stay outside the submitted files.

The submission branch is `dev/zhuohongcun`, and the target is `master`. Development starts from the shared repository history. Apply the reviewed Stage 3 changes to that branch, check the staged file list and push the new commit. An extracted ZIP has source files but does not establish Git ancestry. If the base has advanced or local changes are unknown, compare and validate them before publishing. The separate operating guide gives the commands for the checked source.

The functional PR targets master and is created ready for review, with automatic merge disabled. The Python checks and blocking gates job must run for its current commit. The shared CI workflow and use-record checker retain the original rules. Existing log entries remain unchanged, and Stage 3 records are appended. Genuine designated-tool session evidence and source-owner review are required before merge. The maintainer merges only after the required checks and reviews pass. Local test results do not replace remote checks.

The Stage 3 checklist assigns the module artifacts and the team acceptance work. The final course submission also needs genuine supervised-session records, plan and test approvals, evaluations and individual contributions. This module report does not certify completion of the whole team submission.
