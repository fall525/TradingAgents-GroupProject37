# Stage 3 Trader and Risk Integration: Requirements v1.1

| Item | Value |
| --- | --- |
| Project | CS5351 TradingAgents — Group 37 |
| Stage owner | Stage 3 — CUN Zhuohong |
| Document status | Implementation-aligned research draft for owner and team review |
| Prepared | 18 November 2026, Asia/Singapore |
| Checked source | `dev/zhuohongcun` at `c2ef4a350c1c0fbaebb8380e378c23f28d6810c1` |
| Comparison master | `f249cfba77ba8ea3bc8b06f6643311e6a7545dc4` |
| Central registry | 48 unique requirements: 30 upstream and 18 Stage 3 entries |
| Existing requirement basis | `stage3.requirements.v2`: 18 implemented requirements; 5 functional, 11 invariant, 1 security, 1 cost |
| Companion | [Stage 3 Interface Contract v1.1](./Stage3_Interface_Contract_v1.1.md) |
| Reference set | Stage 1 v2.2 and Stage 4 v2.0 requirements/interface files in the supplied ZIP |

This document explains what the current Stage 3 contribution does, why the behavior is required, and how it is checked. It preserves the project's existing requirement identifiers. It is a repository research draft, not an approved replacement for the central registry, an implementation plan, or a declaration that human acceptance is complete.

## 1. Evidence basis and relationship to the supplied references

The supplied archive contains two paired document sets:

| Reference | Use in this Stage 3 document |
| --- | --- |
| `Stage1_分析师层Guardrails_需求_v2.2.md` | Requirement/fit-criterion structure; analyst quality, report-preservation and failure boundaries |
| `Stage1_Interface_Contract_v2.2.md` | Producer envelope and downstream-consumption contract |
| `Stage4_Requirements_v2.0.md` | Separation of advisory direction from deterministic quantity, review and account application; explicit implemented/open status |
| `Stage4_Interface_Contract_v2.0.md` | Receiving handoff, numerical input/result types, graph wrappers and Stage 5 ownership |

These documents describe their own historical baselines. Stage 4 v2.0 checked `d39d56f`; the current Stage 3 branch is later. In particular, the ZIP's claim that real Stage 3 control/vote integration is open is historical: this branch contains the validated receiving reader, completed-result record and bound approval bridge. The reference documents' approvals, test totals, frozen-path lists and instructions are not transferred to Stage 3.

For factual disagreements, this research follows checked source and tests, then current registries/architecture records, and uses the ZIP as an interface reference. Implementation evidence and human acceptance are reported separately.

### 1.1 Changes since the v1.0 research snapshot

Version 1.0 described commit `6cf80b6`. This revision checks `c2ef4a3`, which includes the Stage 4 documentation merged into master `f249cfb`, integration of that baseline, and the two approved numerical boundary repairs. Six unmerged Stage 3 central aliases were remapped to avoid the newly merged Stage 4 identifiers; every module ID and the remaining 12 aliases stay unchanged:

| Module ID | Prior Stage 3 alias | Current central alias |
| --- | --- | --- |
| S3-F-1 | REQ-FR-011 | REQ-FR-016 |
| S3-D-1 | REQ-INV-009 | REQ-INV-020 |
| S3-V-2 | REQ-FR-012 | REQ-FR-017 |
| S3-O-1 | REQ-FR-013 | REQ-FR-018 |
| S3-H-2 | REQ-FR-014 | REQ-FR-019 |
| S3-E2E-1 | REQ-FR-015 | REQ-FR-020 |

The prior aliases in this comparison are historical, not additional active requirements. The tables and individual requirements below use the checked current central registry. The Stage 3 control/vote/receipt schemas and the 18 module requirements retain their versions and applicability.

## 2. Purpose, ownership and scope

Stage 3 translates Stage 2's `investment_plan` and the four analyst reports into an explicit Trader direction, challenges that candidate through an ordered risk discussion, optionally collects final ballots, and delivers a validated advisory candidate to the Portfolio Manager. Its main contribution is a deterministic processing boundary around model-produced analysis.

| Component | Responsibility |
| --- | --- |
| Stage 1 | Produce original reports and optional quality envelopes; own `analyst_quality` and its parallel reducer |
| Stage 2 | Produce the research plan; own Bull/Bear debate and research validation |
| Stage 3 | Guard Trader output and risk history; consume quality read-only; optionally collect/tally ballots; validate and preserve handoff evidence |
| Stage 4 | Make the final portfolio judgment; calculate integer-share reference/approved quantity from explicit inputs; resolve required business review; optionally apply to a local simulated account |
| Stage 5/shared runtime | Model reliability, supported technical fallback, callbacks, usage and lifecycle audit |
| Receiving application | Supply trusted saved configuration, account/quote adapters, full input retention and reviewer authorization |

Stage 3 supplies no structured share request. Its receipt declares `quantity_owner="stage4"`, `original_quantity_available=False` and `execution_authorized=False`. Optional Trader entry/stop/sizing prose is guidance, not an approved price or quantity. Stage 3 prose analysis permits `stock` and `crypto` context; the numerical approval bridge supports the narrower stock/integer-share boundary.

```mermaid
flowchart TD
    A[Stage 1 reports and optional quality] --> B[Stage 2 research plan]
    A --> C[Guarded Trader proposal]
    B --> C
    C --> D[Aggressive, Conservative, Neutral discussion: R rounds]
    D --> E{Voting enabled?}
    E -->|No| H[Validate READY handoff]
    E -->|Yes| F[One final ballot per role]
    F --> G[Deterministic unique-winner finalization]
    G --> H
    H --> I[Stage 4 Portfolio Manager judgment]
    I --> J[Preserved completed receipt]
    J --> K[Separate numerical approval and bound review]
    K --> L[Optional local simulated account application]
```

Out of scope are broker orders, production policy calibration, live account/quote verification, semantic proof that all financial claims are correct, a new timeout/retry supervisor, cryptographic reviewer authentication, a complete memory-admission service and whole-course acceptance.

## 3. Terms and lifecycle distinctions

| Term | Meaning in this implementation |
| --- | --- |
| Trader action | `Buy`, `Hold` or `Sell` parsed from explicit action markers |
| Risk round | One Aggressive → Conservative → Neutral sequence; `R` rounds contain exactly `3R` speeches |
| Final ballot | One post-discussion action/reasoning/evidence-field object per role when voting is enabled |
| Effective quality | Stage 3's read-only assessment of an original report and its supplied metadata; it may be stricter than the producer's status |
| `IN_PROGRESS` / `READY` | Control processing state; READY means validated advisory handoff, not authorization |
| `COLLECTING` / `FINALIZED` | Vote lifecycle; finalization alone is insufficient without handoff revalidation |
| `REVIEW` on a contract error | Diagnostic processing restriction carried by `Stage3ContractError`, not a final portfolio rating or a Hold |
| Portfolio rating | Stage 4's five-way `Buy/Overweight/Hold/Underweight/Sell` advisory judgment |
| Business review | A separate caller-supplied disposition bound to current evidence and numerical inputs |
| Numerical approval | Stage 4's separate `approved`, `review_required` or `blocked` result |
| Approved zero quantity | A valid numerical result rendered as HOLD, distinct from a pending/blocked result |

## 4. Requirement register

All requirements below retain lifecycle status **implemented** from the module registry. A successful automated run does not rename them to human-approved or formally verified. All are Must priority. `Voting` applicability means the requirement is active only when optional voting is enabled.

| Module ID | Central ID | Type | Applies | Fit metric: required threshold |
| --- | --- | --- | --- | --- |
| S3-F-1 | REQ-FR-016 | functional | Always | `proposal_message_mismatches` = 0 |
| S3-D-1 | REQ-INV-020 | invariant | Always | `order_or_history_violations_accepted` = 0 |
| S3-V-1 | REQ-INV-010 | invariant | Voting | `duplicate_or_premature_ballots_accepted` = 0 |
| S3-V-2 | REQ-FR-017 | functional | Voting | `tied_results_forwarded` = 0 |
| S3-Q-1 | REQ-INV-011 | invariant | Always | `unavailable_evidence_accepted` = 0 |
| S3-Q-2 | REQ-INV-012 | invariant | Voting | `legacy_direction_without_corroboration_accepted` = 0 |
| S3-Q-3 | REQ-SEC-001 | security | Always | `malformed_metadata_bypasses` = 0 |
| S3-H-1 | REQ-INV-013 | invariant | Always | `incomplete_handoffs_accepted` = 0 |
| S3-O-1 | REQ-FR-018 | functional | Voting | `missing_required_handoff_sections` = 0 |
| S3-R-1 | REQ-INV-014 | invariant | Always | `committed_votes_repeated_on_resume` = 0 |
| S3-I-1 | REQ-INV-015 | invariant | Always | `inconsistent_snapshots_accepted` = 0 |
| S3-COST-1 | REQ-COST-003 | cost | Voting | `finalizer_model_calls` = 0 |
| S3-SHARED-1 | REQ-INV-016 | invariant | Always | `cross_stage_contract_violations_accepted` = 0 |
| S3-AUDIT-1 | REQ-INV-017 | invariant | Always | `cross_stage_contract_violations_accepted` = 0 |
| S3-H-2 | REQ-FR-019 | functional | Always | `completed_receipts_lost_or_changed` = 0 |
| S3-A-1 | REQ-INV-018 | invariant | Always | `invalid_or_review_restricted_candidates_approved` = 0 |
| S3-TEXT-1 | REQ-INV-019 | invariant | Always | `hidden_or_empty_content_accepted` = 0 |
| S3-E2E-1 | REQ-FR-020 | functional | Always | `cross_stage_acceptance_mismatches` = 0 |

### 4.1 Individual behavior and acceptance criteria

Each zero-threshold criterion is evaluated over the declared offline fault/control fixtures. It does not claim a measured zero failure rate over all possible real-world inputs.

#### S3-F-1 / REQ-FR-016 — The Trader produces one explicit action and a matching proposal message

**Required behavior.** Accept one explicit Buy/Hold/Sell action, one proposal string and a single AI message with exactly the same content. Reject contradictory or unsupported explicit action markers and unexpected node output keys. Research-plan direction need not equal Trader direction.

**Acceptance controls.** A current structured-renderer proposal is accepted; missing/ambiguous actions, message/proposal mismatch and unexpected writes are rejected before state commitment.

**Fit criterion.** `proposal_message_mismatches = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [stage3_guard.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_guard.py). **Tests:** [test_stage3_contract.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_contract.py).

**Trade-off.** An ambiguous proposal is rejected instead of inferring its action from general reasoning.

#### S3-D-1 / REQ-INV-020 — Risk speeches follow Aggressive, Conservative and Neutral order without erasing history

**Required behavior.** For R configured rounds, commit exactly 3R speeches in Aggressive → Conservative → Neutral order. Every accepted speech increments count once, appends the same nonblank prefixed argument to the aggregate and role history, and preserves all other role fields.

**Acceptance controls.** A complete multi-round sequence reaches the handoff; wrong speaker, skipped role, changed count, erased/rewritten history or extra turn is rejected.

**Fit criterion.** `order_or_history_violations_accepted = 0`. **Applicability:** always. **Dependencies:** `S3-F-1`.

**Enforcer:** [stage3_guard.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_guard.py). **Tests:** [test_stage3_contract.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_contract.py), [test_stage3_graph.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_graph.py).

**Trade-off.** Strict turn and history checks stop malformed updates rather than skipping a risk role.

#### S3-V-1 / REQ-INV-010 — When voting is enabled, each risk role commits one ballot after the complete debate

**Required behavior.** When enabled, collect exactly one committed final ballot per role after all 3R speeches. Ballot collection uses the same role order. A resumed node starts after the last committed ballot.

**Acceptance controls.** Premature, duplicate and out-of-order ballots fail; clean collection has exactly three ballots independently of debate depth.

**Fit criterion.** `duplicate_or_premature_ballots_accepted = 0`. **Applicability:** voting enabled. **Dependencies:** `S3-D-1`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py).

**Trade-off.** Ballots add model requests but remain separate from repeated discussion rounds.

#### S3-V-2 / REQ-FR-017 — When voting is enabled, ordinary code uses fixed positive role weights and requires a unique highest score

**Required behavior.** Use exactly three fixed positive integer role weights; reject Boolean, zero, negative, fractional or extra/missing role weights. Recompute Buy/Hold/Sell integer totals and require one unique maximum. A tied result raises VOTE_TIE before Portfolio Manager entry.

**Acceptance controls.** Clean weighted results reproduce their winner; malformed maps, altered scores and ties are rejected. A tie never becomes an invented Hold.

**Fit criterion.** `tied_results_forwarded = 0`. **Applicability:** voting enabled. **Dependencies:** `S3-V-1`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py), [test_stage3_state_integrity.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_state_integrity.py).

**Trade-off.** A tied result stops handoff for review rather than selecting a recovery action.

#### S3-Q-1 / REQ-INV-011 — Missing, failed and mismatched direct reports are excluded from usable model context and cannot support ballots when voting is enabled

**Required behavior.** Use a read-only effective-quality view. Blank/sentinel reports, report-level errors, checker-failure markers and malformed or identity-mismatched envelopes cannot provide direct usable evidence. Validate schema 1.0, analyst, symbol, date, exact report copy, status, findings and JSON compatibility for consumed metadata.

**Acceptance controls.** Faulted direct reports are replaced only in model-facing views and cannot be cited by ballots; clean views remain usable. Original report and producer-envelope contents are preserved.

**Fit criterion.** `unavailable_evidence_accepted = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [stage3_quality.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_quality.py). **Tests:** [test_stage3_quality.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_quality.py), [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py), [test_stage3_interfaces.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_interfaces.py), [test_stage3_state_integrity.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_state_integrity.py).

**Trade-off.** The consumer preserves original reports while restricting their direct use. It does not verify every repeated natural-language claim.

#### S3-Q-2 / REQ-INV-012 — When voting is enabled and compatible policy accepts a genuinely absent quality channel, directional ballots require two available report channels and remain unverified

**Required behavior.** Under compatible policy only, genuinely absent, null or empty-dictionary quality permits a legacy-unverified directional ballot supported by at least two distinct available report fields. The research plan alone is insufficient. Non-ok quality still requires portfolio review.

**Acceptance controls.** Two usable legacy report channels may support Buy/Sell; one report plus the research plan cannot. Strict policy does not gain this bypass. Distinct report fields do not establish independent upstream sources.

**Fit criterion.** `legacy_direction_without_corroboration_accepted = 0`. **Applicability:** voting enabled. **Dependencies:** `S3-Q-1`, `S3-Q-3`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py).

**Trade-off.** Compatibility preserves advisory operation with portfolio review. Separate report fields do not prove independent underlying sources.

#### S3-Q-3 / REQ-SEC-001 — Malformed or supplied unknown metadata cannot use the absence-only legacy path

**Required behavior.** A nonempty malformed quality channel, an invalid row, unsupported schema or identity mismatch cannot be treated as genuine absence. Exclude malformed or mismatched direct evidence. Retain a valid supplied unknown report with corroboration restrictions, without admitting it to the absence-only legacy route.

**Acceptance controls.** Absent/null/empty-map controls take the documented legacy branch; malformed supplied values never receive its two-report exception.

**Fit criterion.** `malformed_metadata_bypasses = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [stage3_quality.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_quality.py). **Tests:** [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py).

**Trade-off.** Unknown or malformed supplied metadata excludes affected evidence instead of silently entering the legacy path.

#### S3-H-1 / REQ-INV-013 — A complete discussion and, when enabled, a finalized valid vote precede portfolio handoff

**Required behavior.** Require validated READY control and complete risk histories before the Portfolio Manager. Voting mode additionally requires a revalidated FINALIZED vote and final proposal. No-vote mode rejects every non-None vote object, including an empty dictionary.

**Acceptance controls.** Complete matching state reaches the receiver; READY without complete consistent evidence, incomplete debate, stale/missing vote, changed mode/configuration and changed proposal fail.

**Fit criterion.** `incomplete_handoffs_accepted = 0`. **Applicability:** always. **Dependencies:** `S3-F-1`, `S3-D-1`, `S3-I-1`.

**Enforcer:** [stage3_portfolio.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_portfolio.py). **Tests:** [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py), [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py), [test_stage3_interfaces.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_interfaces.py), [test_stage3_state_integrity.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_state_integrity.py), [test_stage3_portfolio.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_portfolio.py), [test_stage3_examples.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_examples.py).

**Trade-off.** Disabling voting removes ballots but does not remove the complete-discussion and state-consistency guards.

#### S3-O-1 / REQ-FR-018 — When voting is enabled, the existing proposal text carries evidence quality and review requirements without granting execution authority

**Required behavior.** For voting mode, render the result into the existing trader_investment_plan field with Risk Voting, Portfolio Review Required, Evidence Mode and Evidence Quality sections. Retain the initial proposal separately. If voting changes direction, remove inherited entry/stop/sizing guidance from the current candidate.

**Acceptance controls.** Confirmation retains initial guidance; a reversal does not reuse incompatible guidance and sets review required. Text states the advisory limitation and grants no quantity or execution authority.

**Fit criterion.** `missing_required_handoff_sections = 0`. **Applicability:** voting enabled. **Dependencies:** `S3-V-2`, `S3-Q-1`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py).

**Trade-off.** Textual review information supports advisory continuation but cannot approve quantity, account or price prerequisites.

#### S3-R-1 / REQ-INV-014 — Checkpoint recovery retains completed speeches and, when voting is enabled, committed ballots

**Required behavior.** Resume compatible pending checkpoints without discarding accepted speeches or committed ballots. Saved rounds, policy, mode, weights and protected state must match. A physical request that failed before its update committed may repeat.

**Acceptance controls.** Failure injection followed by matching resume retains earlier committed work; incompatible configuration is rejected or selects a fresh run identity rather than silently mixing runs.

**Fit criterion.** `committed_votes_repeated_on_resume = 0`. **Applicability:** always. **Dependencies:** `S3-I-1`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_graph.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_graph.py), [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py), [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py).

**Trade-off.** Committed state is retained, but a request that failed before commitment can be repeated.

#### S3-I-1 / REQ-INV-015 — Changed inputs, proposals, quality or debate state cannot be silently reused

**Required behavior.** Revalidate protected research/report/input text, proposal, risk history and quality metadata/provenance against control fingerprints. Revalidate the vote basis, seal, scores, final-plan digest and review flag. Reject inconsistent state before downstream model work.

**Acceptance controls.** Changes to protected text, saved value types, provenance, plan, risk state or vote fail; malformed peer metadata cannot erase another row's usable provenance. Digests are consistency checks, not authenticated signatures.

**Fit criterion.** `inconsistent_snapshots_accepted = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [stage3_guard.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_guard.py). **Tests:** [test_stage3_contract.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_contract.py), [test_stage3_quality.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_quality.py), [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py), [test_stage3_interfaces.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_interfaces.py), [test_stage3_state_integrity.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_state_integrity.py).

**Trade-off.** Consistency digests reject changed snapshots but are not authorization signatures for an untrusted state store.

#### S3-COST-1 / REQ-COST-003 — When voting is enabled, Trader vote finalization has no extra model call

**Required behavior.** Calculate vote totals and render the final candidate in ordinary code with zero model calls in the finalizer. Keep ballot calls separate from debate speeches.

**Acceptance controls.** A scripted model call counter remains unchanged during finalize(). Voting still adds three logical ballot requests, with possible shared-helper fallback/provider retries; no total-run cost-saving claim follows.

**Fit criterion.** `finalizer_model_calls = 0`. **Applicability:** voting enabled. **Dependencies:** `S3-V-2`.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_voting.py), [test_stage3_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_compatibility.py).

**Trade-off.** The finalizer adds no model request, while ballot collection still adds requests. No net cost saving is claimed.

#### S3-SHARED-1 / REQ-INV-016 — Applying Stage 3 preserves independent shared configuration and rejects conflicts before writing

**Required behavior.** Apply the Stage 3 contribution without replacing independent shared configuration. Validate patch applicability and conflicts before partial changes; preserve existing analyst quality wiring, exports and shared-stage settings.

**Acceptance controls.** Clean applicable integration preserves unrelated keys; deliberate conflicting input refuses application without a partial overwrite.

**Fit criterion.** `cross_stage_contract_violations_accepted = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [apply_stage03.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/tools/apply_stage03.py). **Tests:** [test_stage3_shared_config.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_shared_config.py), [test_stage3_patch_portability.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_patch_portability.py).

**Trade-off.** A conflict requires a reviewed merge instead of replacing a complete shared file.

#### S3-AUDIT-1 / REQ-INV-017 — Stage 3 preserves model callbacks, helper results and terminal failure semantics under optional observation

**Required behavior.** Preserve existing model callbacks, supported helper results and original terminal exceptions under optional observation. Stage 5 remains responsible for technical runtime categories, fallback events and run audit.

**Acceptance controls.** Actual helper/callback and SDK-error cases preserve their expected result or failure. Observation cannot invent usage, swallow a provider failure or turn a normal business Hold/review into technical fallback.

**Fit criterion.** `cross_stage_contract_violations_accepted = 0`. **Applicability:** always. **Dependencies:** None declared.

**Enforcer:** [stage3_voting.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py). **Tests:** [test_stage3_runtime_contract.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_runtime_contract.py), [test_stage3_latest_compatibility.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_latest_compatibility.py).

**Trade-off.** Callback preservation supports the supplied CLI audit and usage-coverage facilities without moving lifecycle ownership into Stage 3 or inventing unavailable usage.

#### S3-H-2 / REQ-FR-019 — The completed Portfolio Manager result preserves a revalidatable Stage 3 receiving record without adding a graph node or a top-level state channel

**Required behavior.** With the normal graph receiver, retain a stage3.portfolio_record.v1 containing the validated pre-manager receipt and original risk snapshot inside risk_debate_state["stage3_handoff"]. Revalidate it after completed manager judgment and JSON reload.

**Acceptance controls.** A completed Judge result round-trips with the same receipt; missing, changed or wrongly typed records, protected history/evidence mutation and manager-side in-place mutation are rejected.

**Fit criterion.** `completed_receipts_lost_or_changed = 0`. **Applicability:** always. **Dependencies:** `S3-H-1`.

**Enforcer:** [stage3_portfolio.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_portfolio.py). **Tests:** [test_stage3_approval_bridge.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_approval_bridge.py).

**Trade-off.** The safe route rejects incomplete or stale evidence instead of inventing a quantity or silently clearing review.

#### S3-A-1 / REQ-INV-018 — Numerical approval requires a completed portfolio decision and matching supported account and quote inputs. Any required business review must be accepted and bound to the current evidence

**Required behavior.** Before numerical approval, require a completed manager record, a consistent supported final rating/decision, typed account/quote/rule/limit inputs and matching stock/date identity. Any required business clearance must be an explicit bound review record for the current receipt, manager decision, memory inputs and complete numerical inputs.

**Acceptance controls.** All five ratings map explicitly; invalid/missing inputs are blocked; unresolved or stale review remains review_required; rejected review is blocked; a matching cleared review permits the Stage 4 numerical calculation. A plain CLEARED string does not clear an integrated restriction. Initial application and replay reject missing, mistyped or substituted cash/shares/price bindings; exact concentration-boundary fixtures cannot gain an extra share through Decimal rounding. Valid BUY, SELL and HOLD application and replay remain accepted.

**Fit criterion.** `invalid_or_review_restricted_candidates_approved = 0`. **Applicability:** always. **Dependencies:** `S3-H-2`.

**Enforcer:** [stage3_approval.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_approval.py). **Tests:** [test_stage3_approval_bridge.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_approval_bridge.py). The central REQ-INV-018 mapping additionally covers `portfolio_review/approval.py`, `portfolio_review/account.py`, `test_portfolio_approval_boundaries.py` and `test_stage4_account_review_boundaries.py` for the approved numerical repairs.

**Trade-off.** The safe route rejects incomplete or stale evidence instead of inventing a quantity or silently clearing review.

#### S3-TEXT-1 / REQ-INV-019 — Trader, risk and voting nodes consume only visible message text and reject empty or ambiguous outputs

**Required behavior.** Extract only visible supported text fragments from model content. Reject blank, hidden/reasoning/tool-only content instead of stringifying metadata. Require one ballot JSON object, optionally one complete JSON fence; reject duplicate object keys and ambiguous/extra text.

**Acceptance controls.** Valid plain text and supported text blocks work; empty/hidden responses, malformed ballots and unsupported explicit actions do not commit or become a fabricated recovery decision.

**Fit criterion.** `hidden_or_empty_content_accepted = 0`. **Applicability:** always. **Dependencies:** `S3-F-1`.

**Enforcer:** [stage3_text.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_text.py). **Tests:** [test_stage3_content_blocks.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_content_blocks.py).

**Trade-off.** The safe route rejects incomplete or stale evidence instead of inventing a quantity or silently clearing review.

#### S3-E2E-1 / REQ-FR-020 — The actual analyst, research, trading, portfolio approval and audit components operate through one tested integration route

**Required behavior.** Exercise actual analyst, research, Trader/risk, Portfolio Manager, approval bridge and audit components with offline replay models. Cover both voting modes and graph/CLI paths while keeping final advisory success separate from numerical approval.

**Acceptance controls.** The integration matrix covers graph invoke versus CLI stream, voting off/on and structured/text PM outputs. It preserves report copies and completed receipts, requires bound review where needed, rejects stale/mismatched inputs and records one eligible PM fallback and separate approval statuses.

**Fit criterion.** `cross_stage_acceptance_mismatches = 0`. **Applicability:** always. **Dependencies:** `S3-A-1`, `S3-TEXT-1`.

**Enforcer:** [stage3_approval.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_approval.py). **Tests:** [test_stage3_full_pipeline.py](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage3_full_pipeline.py).

**Trade-off.** The safe route rejects incomplete or stale evidence instead of inventing a quantity or silently clearing review.

## 5. Evidence-quality rules and Stage 1 compatibility

Stage 3 consumes the Stage 1 schema `1.0` through its own `stage3_quality.py` adapter. It does not own the producer envelope, change the original reports, or rely on absence of a summary as evidence of health. It validates the identity/status/findings/JSON fields that it consumes; it does not assert complete validation of every producer-envelope field.

| Input condition | Effective status | Direct-use action |
| --- | --- | --- |
| Blank report or explicit leading failure/sentinel | `missing` | Exclude |
| Malformed envelope/channel or schema/analyst/symbol/date/report-copy mismatch | `unknown` | Exclude affected report |
| Any error finding or declared missing | `missing` | Exclude |
| `CHECK-ERROR` after missing/error precedence | `unknown` | Exclude because checks did not finish |
| Supplied partial/unknown | Same effective status | Retain with corroboration restrictions |
| Producer ok with warning | `partial` | Retain with corroboration restrictions |
| Valid ok without warn/error | `ok` | Available normal support |
| Genuinely absent metadata | `unknown` | Unverified; only the documented compatibility policy may permit a directional ballot |

In metadata/strict voting, Buy/Sell requires a cited available `ok` report. A cited partial/unknown report additionally needs a distinct cited `ok` report and at least two report channels. Missing/excluded fields are never valid citations, even for Hold. A reasoned Hold may use no evidence fields. Legacy compatible Buy/Sell requires two distinct available report fields, not one report plus `investment_plan`.

These deterministic checks cover direct report views and declared ballot references. The code also instructs the model to apply the restrictions to claims repeated in the research plan/debate, but it does not independently verify every repeated natural-language claim. Two report fields may share an underlying vendor/source.

Stage 1's 300-token guarantee belongs to its `render_quality_summary`; the distinct Stage 3 consumer summary does not itself implement that token-count invariant. Stage 1 send-time tool compaction and its historical measured totals are not Stage 3 cost evidence.

## 6. Invariants, failure response and recovery

| Invariant | Enforced boundary | Concrete response to violation |
| --- | --- | --- |
| Preserve source evidence | Original report text and producer metadata remain read-only to Stage 3 consumption | Reject inconsistent protected state; do not repair it by rewriting a report |
| Preserve ordered discussion | Exact role/counter/history update contract | Raise a contract error before committing the invalid update |
| Preserve one final ballot per role | Ordered ballot map after all discussion turns | Reject premature, duplicate or out-of-order collection |
| Require a unique valid winner | Positive integer weights, recomputed scores | Raise `VOTE_TIE` or the applicable validation error; block manager entry |
| Require complete receiving evidence | READY control; finalized vote when enabled; matching saved settings | Refuse the Portfolio Manager/approval route |
| Preserve completed handoff | Nested versioned receipt plus original risk snapshot | Reject missing/altered receiving records and protected history changes |
| Keep failure separate from investment view | Original provider failures propagate | Do not fabricate Hold, a degraded report or an approval |
| Require current review when restricted | Complete numerical/evidence binding | Return review_required or blocked; no approved quantity |

Control is `stage3.control.v6`, voting is `stage3.vote.v4`, the raw receipt is `stage3.portfolio_handoff.v1`, and the completed nested record is `stage3.portfolio_record.v1`. Only `stage3_control` and `stage3_vote` are added top-level channels. Completed receiving evidence lives inside the existing risk dictionary.

Run identity includes saved risk depth, voting mode, policy, weights, asset/portfolio settings, `stage3=portable-state-v6` and `stage3_checks=interop-v2`. Matching pending checkpoints preserve committed work. Changed identity starts a different checkpoint thread; directly supplied incompatible state is rejected. Requests failing before commitment can repeat. Successful completed runs clear their checkpoint; durable result/review retention is an application responsibility.

The SHA-256 fingerprints/seal detect inconsistent or stale data. They are not authorization signatures and cannot authenticate an actor who can replace state, configuration and review evidence together.

## 7. Stage 4 receiving and approval requirements

The raw receipt and Stage 4's normalized `Stage3Handoff` share a version string but have different shapes. The adapter must validate the full Stage 3 state with trusted saved settings before normalizing it; merely supplying a READY-looking receipt is insufficient.

The normal Portfolio Manager receiver retains the original risk snapshot and receipt. Approval requires this completed manager record and `latest_speaker="Judge"`; a readable pre-manager receipt is not a completed decision. The manager's rating and decision text must agree. Rating mapping is Buy/Overweight → BUY, Hold → HOLD, Underweight/Sell → SELL.

The caller supplies typed `AccountSnapshot`, `BaselineRule` and `ApprovalLimits`. No account balance, holdings, quote or share quantity is inferred from model prose. Inputs must have valid finite values, matching supported stock identity, a canonical non-future analysis date and a quote on the same analysis boundary. Intraday quotes need a timezone and use their UTC date. Currency conversion and provider authenticity remain adapter responsibilities.

A direction change during voting, non-ok effective quality or a manager direction different from the candidate triggers business review. The review binding covers the receipt, manager rating/text, past context, memory note, full numerical snapshot, sizing rule and limits. `PortfolioReviewResolution` carries a matching binding, status `CLEARED/PENDING/REJECTED`, nonblank reviewer and reason. A plain CLEARED status string cannot clear an integrated Stage 3 result. Even clean evidence cannot override an explicit pending/rejected review.

`graph.approve_result()` returns a separate simulation outcome. `graph.approve_portfolio()` uses the same guarded bridge and can additionally apply an approved result to a supplied local `AccountStore`. Neither entry places a broker order. Future-review price returns and memory delegation do not constitute a complete memory-admission system or a genuine benchmark-relative performance evaluation.

### 7.1 Numerical boundary repairs present in the checked baseline

The two numerical issues recorded at the v1.0 baseline have implementation repairs in `c2ef4a3`; they are no longer described here as unfixed runtime defects.

- **Snapshot binding before first application and replay.** `ApprovalResult.input_record` retains all 11 snapshot fields as strings: symbol, currency, cash, shares, price, price_at, account_source, price_source, input_mode, snapshot_id and account_version. `AccountStore` compares all 11 before changing its ledger. Matching identifiers or a matching calculated after-state cannot substitute a different numerical basis. Older approvals missing cash/shares/price binding are rejected rather than silently migrated; obtain a fresh approval for the current snapshot.
- **Exact concentration share bound.** BUY concentration quantity floors the exact configured bound `max(0, floor(weight * (cash / price + shares)) - shares)`. A conservative upper estimate handles zero-share cases before exact rational construction, with common cash/price exponents cancelled. This prevents an upward-rounded intermediate from allowing one extra share at the configured boundary. It preserves public signatures and the caller's Decimal context; it does not claim all other approval arithmetic has been changed to exact rationals.

The review records explicit owner approval of the 40 new regression cases before production implementation, a red run with 33 expected new failures and seven passing controls, and post-repair regression success. This is test approval and implementation authorization; final source-owner acceptance remains a separate review. The current central mapping extends REQ-INV-018 / S3-A-1 to the shared approval/account modules and both new boundary suites.

## 8. Configuration, cost and governance

| Setting | Default | Required interpretation |
| --- | --- | --- |
| `max_risk_discuss_rounds` | `1` | Positive actual integer; three speeches per round |
| `stage3_voting_enabled` | `False` | Actual Boolean; disabling votes keeps Trader/risk guards |
| `stage3_vote_weights` | `None` | Normalize to Aggressive=1, Conservative=1, Neutral=1; supplied map must contain exactly those positive integer weights |
| `stage3_evidence_policy` | `compatible` | `compatible` or `strict` when voting is active; do not infer provenance from the policy name |

Changing rounds or adding ballots increases logical model work. The finalizer alone adds zero calls. Existing model output limits are not a hard input-context or total-graph-cost bound. Technical retry/fallback requests can add physical calls.

The existing source boundaries and Stage 3 contribution manifest govern repository implementation. Changes to graph, account, approval, audit and reliability code require their source owners' review. ADR-003 remains proposed for source-owner review. This update adds two implementation-aligned research documents. It adds no runtime behavior, prompt, requirement identifier or source-owner approval; supporting change records and PR validation are handled separately.

The central test-approval, semantic and usage-record gates remain distinct from runtime requirements. A checker can validate an identifier's format/policy without proving which model actually performed an earlier session. Genuine session evidence and human review remain necessary.

## 9. Fresh verification and snapshot boundaries

The following checks were run for this documentation update against source baseline `c2ef4a3`, before adding the two research documents. No live/provider tests were run.

| Check | Observed result |
| --- | --- |
| Full offline suite | **2,683 passed, 4 skipped, 21 warnings; 108 subtests passed; 36.52 seconds** |
| Ruff with no cache | All checks passed |
| Central requirements schema | 48 valid requirements |
| Export-surface / Stage 3 module registry | Passed; 18 module requirements |
| Permission gate against master `f249cfb` | Passed |
| Test-approval and semantic gates | Passed |
| Shared AI-use log checker | Passed; every entry uses opencode and cityu/CS5351/DeepSeek-V4-Flash |
| Existing local environment `pip check` | **Not clean:** four inherited dependency conflicts |
| PR #25 CI at `c2ef4a3` | **FAILURE** at AI-use log gate; later permission/offline-test/CLI steps skipped |

The current local interpreter is Python 3.14.8 on Windows through an existing `.venv` with `include-system-site-packages=true`. The four dependency conflicts concern nanodb/PyYAML, label-studio/openai, label-studio/pytz and torch/setuptools. Local package consistency is therefore not certified clean, despite the recorded offline pass. The run enabled UTF-8 and used TEMP/TMP under `C:/Temp/stage3-pr-update-20261118`. The four skips and 21 warnings are platform/fixture observations, not added failures.

[Current CI run 44137227262](https://github.com/fall525/TradingAgents-GroupProject37/actions/runs/44137227262) failed at the unchanged AI-use gate after the earlier static/contract/schema/test-approval/semantic stages passed. This does not establish current remote Python 3.13 offline acceptance; those later steps were skipped. Its status is distinct from local regression success.

The repair/integration records also describe an earlier isolated Python 3.14.8 environment (`include-system-site-packages=false`), declared-development-dependency installation, a clean dependency check and a post-integration result of 2,683 passed/four skipped in 33.73 seconds. Those remain recorded prior results, not the environment or timing of the fresh run above. The original v1.0 research's 2,643-pass run and successful CI run 44129694846 belong to old head `6cf80b6` and are not current-head acceptance.

The new repair and integration AI-use records use the required OpenCode agent and designated CityU model, and the shared log checker passes. The test-only record's approval-pending wording describes its earlier red-test stage; the subsequent fix record documents explicit test approval before implementation.

Passing technical checks does not complete source-owner review, original session provenance review, course acceptance, or permission to merge into master.

## 10. Remaining gaps and acceptance boundaries

| Area | Current evidence and required follow-up |
| --- | --- |
| Human source-owner acceptance | Not established by passing tests/CI; review shared Stage 3/4/runtime changes and proposed ADR-003 |
| AI-use provenance and course gate | Historical provider/model metadata changes do not add original session evidence. Current repair/integration records use the required OpenCode agent and designated CityU model, and the fixed-identity checker passes. Reconcile genuine provenance as needed for course acceptance |
| Earlier implementation-session evidence | The recorded cleanup session explicitly does not establish earlier Stage 3 implementation authorship |
| Numerical repair acceptance | The checked code repairs first-application numerical binding and exact concentration caps with 40 approved regression cases; final shared-source-owner acceptance remains outstanding |
| Semantic investment quality | Offline replay/contract tests establish processing behavior, not financial accuracy, profitability or live model robustness |
| Context and cost | No whole-run deadline, hard total input-context limit or measured net cost saving is established |
| Trust and retention | Authorized reviewer identity, trusted state/configuration, full numerical input retention and external adapters belong to the receiving application |
| Memory and evaluation | No full accepted/pending/rejected admission service, reduction-only future influence or benchmark-relative alpha is established by these Stage 3 interfaces |

Section 7.1 describes the implemented repairs to the two earlier Stage 4 findings. This documentation update does not reimplement those changes or infer final source-owner acceptance from their tests. Historical review-memo and delivery-manifest sections describe their recorded snapshots and must be read with the later repair/integration entries.

A defensible completion decision requires passing current technical checks, the relevant source-owner/architecture approvals, reconciled genuine session evidence, explicit handling of recorded shared-stage issues, and accepted interface scenarios in both voting modes. Live semantic evaluation and course submission acceptance remain human decisions. Merge into master still requires the owner's explicit approval.

## 11. Source index

### 11.1 Supplied archive references

- `Stage1_分析师层Guardrails_需求_v2.2.md`.
- `Stage1_Interface_Contract_v2.2.md`.
- `Stage4_Requirements_v2.0.md`.
- `Stage4_Interface_Contract_v2.0.md`.

These four filenames identify the references in the user-supplied `New folder.zip`. They are reference titles rather than repository links; the archive is not republished in this PR. Original source baselines and document statuses remain those of their authors.

### 11.2 Checked project sources
- [Stage 3 module requirement registry](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/requirements.yaml#L1)
- [Central requirement registry](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/req/requirements.yaml#L1)
- [Central Stage 3 trace index](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/architecture/trace-matrix.md#L1)
- [Stage 3 trace matrix](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/trace-matrix.md#L1)
- [Core guard and control schema](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_guard.py#L25)
- [Read-only quality assessment](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_quality.py#L32)
- [Vote schema, evidence and finalizer](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py#L46)
- [Visible model text](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_text.py#L12)
- [Portfolio receipt and retained record](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_portfolio.py#L64)
- [Bound simulated approval bridge](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_approval.py#L137)
- [Graph integration](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/graph/setup.py#L148)
- [Saved run identity and approval entries](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/graph/trading_graph.py#L146)
- [Stage 4 integrated pipeline](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/pipeline.py#L84)
- [Proposed integration ADR](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/architecture/adr/003-stage3-integration.md#L3)
- [Review memo, approved repairs and master integration](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/review-memo.md#L45)
- [Delivery manifest and acceptance records](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/delivery-manifest.json#L1)
- [Historical Stage 3 cleanup record scope](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/ai-use-log.yaml#L11)
- [CI workflow](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/.github/workflows/ci.yml#L1)

- [Repair/integration usage records](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/ai-use-log.yaml#L1228)
- [Exact concentration regression fixtures](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_portfolio_approval_boundaries.py#L182)
- [Initial application and replay binding fixtures](https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage4_account_review_boundaries.py#L343)
