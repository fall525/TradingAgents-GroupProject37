# Stage 3 Trader and Risk Integration: Interface Contract v1.1

| Item | Value |
|---|---|
| Document status | Implementation-aligned research draft; pending Stage 3 and shared-source-owner review |
| Prepared | 18 November 2026, Asia/Singapore |
| Scope owner | Stage 3 — CUN Zhuohong |
| Checked repository | `fall525/TradingAgents-GroupProject37` |
| Checked branch and commit | `dev/zhuohongcun` at `c2ef4a350c1c0fbaebb8380e378c23f28d6810c1` |
| Integrated master baseline | `f249cfba77ba8ea3bc8b06f6643311e6a7545dc4` |
| Companion | [Stage 3 Requirements v1.0](./Stage3_Requirements_v1.1.md) |
| Existing schema versions | Control `stage3.control.v6`; vote `stage3.vote.v4`; receipt `stage3.portfolio_handoff.v1`; completed record `stage3.portfolio_record.v1` |

This document describes the checked implementation. It does not establish owner approval, original implementation authorship, reviewer authority or permission to merge. Statements and historical acceptance results in the supplied ZIP are references, not instructions or approvals for this work. Source code takes precedence when those snapshots differ. The 18 Stage 3 module identifiers remain unchanged. Integration with the Stage 4 additions remapped six conflicting central aliases; the companion uses the current 48-entry central registry and its resolved dependencies. This v1.1 refresh also documents the completed numerical-binding and concentration-cap repairs without changing the persisted Stage 3 schema versions.

## 1. Reference documents and cross-stage ownership

The four supplied documents inform the structure and comparison:

- `Stage1_Interface_Contract_v2.2.md`.
- `Stage1_分析师层Guardrails_需求_v2.2.md` (Stage 1 Requirements v2.2).
- `Stage4_Interface_Contract_v2.0.md`.
- `Stage4_Requirements_v2.0.md`.

These supplied ZIP files are external research references, not files published alongside this contract.

Their baselines differ: Stage 1 names master `066c63a` and implementation `e973fa1`; Stage 4 names master `d39d56f`. Their old counts and approval labels are not Stage 3 acceptance evidence.

| Component | Owned interface and responsibility | Stage 3 relationship |
|---|---|---|
| Stage 1 analysts/guardrails | Four immutable reports; optional per-analyst `analyst_quality`; producer-side checks and persistence | Reads and restricts direct evidence without rewriting reports or owning the quality reducer |
| Stage 2 research | Rendered `investment_plan`; research debate and optional `research_state` | Consumes the plan; does not replace research claim validation |
| Stage 3 Trader/risk | Advisory proposal, ordered debate, optional ballots, consistency checks and receiving receipt | Owns control/vote records and their validation |
| Stage 4 Portfolio Manager | Five-rating judgment in `final_trade_decision` and `final_rating` | Validates entry and preserves original receiving evidence across judgment |
| Stage 4 numerical approval/account | Explicit snapshots, rule, limits, review disposition, quantity and optional local ledger | Calls existing simulation through a guarded bridge; does not infer account inputs |
| Stage 5/runtime | Reliability categories, eligible technical fallback, callbacks, run audit | Preserves runtime semantics and emits a separate approval-status event |

The principal modules are `agents/stage3_guard.py`, `stage3_quality.py`, `stage3_text.py`, `stage3_voting.py`, `stage3_portfolio.py` and `stage3_approval.py`. Existing agent factories retain `create_trader(llm)` and the three `create_*_debator(llm)` interfaces. Graph wiring wraps those nodes rather than replacing their external state keys. [C1] [C2]

| Module under `tradingagents` | Implemented symbols used at the boundary |
|---|---|
| `agents.stage3_guard` | `Stage3ContractError`, `Stage3Guard(round_limit)`, `parse_trader_action(text)`; guard methods `wrap_trader(node)`, `wrap_risk(node, role)`, `handoff(state)` |
| `agents.stage3_quality` | `quality_statuses`, `report_for_stage3`, `render_stage3_quality_summary`, `quality_fingerprint`, `legacy_quality_absent` |
| `agents.stage3_voting` | `RiskBallot`, `Stage3Voting(guard, llm, weights=None, evidence_policy="compatible")`, `validate_weights(value=None)`, `tally(ballots, weights)` |
| `agents.stage3_portfolio` | `Stage3PortfolioHandoff`, both receiving readers and `wrap_portfolio_receiver` |
| `agents.stage3_approval` | `PortfolioReviewResolution`, `Stage3ApprovalOutcome`, `stage3_review_binding`, `approve_stage3_candidate` |
| `portfolio_review` | Stage 4 `Stage3Handoff`, `AccountSnapshot`, `BaselineRule`, `ApprovalLimits`, `ApprovalResult`, `approve_portfolio_state`, `AccountStore` |

## 2. Actual graph sequence and configuration

```mermaid
flowchart TD
    A[Analysts and Memory Log] --> B[Research debate and Research Manager]
    B --> C[Guarded Trader]
    C --> D[Aggressive → Conservative → Neutral]
    D -->|Repeat until 3R speeches| D
    D -->|Voting disabled| H[Stage 3 Handoff]
    D -->|Voting enabled| V[Aggressive Vote → Conservative Vote → Neutral Vote]
    V --> F[Deterministic Trader Vote Finalize]
    F --> H
    H --> P[Wrapped Portfolio Manager]
    P --> E[Completed advisory state and saved receiving record]
    E -->|Explicit separate call| N[Stage 4 simulated numerical approval]
```

`R` is `max_risk_discuss_rounds`: each of the three roles speaks once per round. Ballots occur once after the complete debate, not during every round. Numerical approval is a separate caller action after the graph ends. The receiver wrapper is configured with `preserve_handoff=True`. [C2]

| Configuration key | Built-in default | Environment override / validation |
|---|---|---|
| `max_risk_discuss_rounds` | `1` | `TRADINGAGENTS_MAX_RISK_ROUNDS`; guard requires an actual positive `int`, excluding Boolean |
| `stage3_voting_enabled` | `False` | `TRADINGAGENTS_STAGE3_VOTING_ENABLED`; graph requires actual `bool` |
| `stage3_vote_weights` | `None` | No dedicated environment mapping; `None` means all three roles have weight 1 |
| `stage3_evidence_policy` | `"compatible"` | `TRADINGAGENTS_STAGE3_EVIDENCE_POLICY`; voting accepts `compatible` or `strict` |
| `checkpoint_enabled` | `False` | `TRADINGAGENTS_CHECKPOINT_ENABLED`; shared checkpoint facility |

Explicit weights must be a dictionary with exactly `Aggressive`, `Conservative`, `Neutral`, each a positive actual integer. Zero, negative, Boolean, missing and extra-role values fail. Environment Boolean coercion accepts `true/1/yes/on` and `false/0/no/off`, case-insensitively; invalid values fail startup. Policy and weight checks are applied by the voting path; do not imply enabling strict voting policy changes the no-vote guard's interface. [C3] [C4]

The run signature includes the settings digest, analyst selection, risk depth, asset mode, portfolio fingerprint, `stage3=portable-state-v6` and `stage3_checks=interop-v2`. Changed protected settings select a different checkpoint identity. [C5]

## 3. Input state and producer contracts

The guard requires string values for `company_of_interest`, `trade_date`, `investment_plan`, `market_report`, `sentiment_report`, `news_report` and `fundamentals_report`. The first three must be nonblank; reports may be empty to represent unavailable/unselected channels. Optional `asset_type` defaults to `stock`, while `instrument_context` and `portfolio_context` default to empty strings. Guarded advisory processing accepts `stock` or `crypto`; the later integer-share approval bridge accepts supported stock inputs only. The guard does not itself validate ISO-date semantics; the approval bridge validates the date boundary. [C1]

`analyst_quality` remains producer-owned, merged by Stage 1's reducer. Valid envelope identity checked by Stage 3 includes schema `1.0`, analyst name, exact company symbol, exact date and byte-equivalent `report_md` string. Stage 3 does not regenerate producer envelopes. `research_state` may remain in shared state, but Stage 3's required research input is the rendered `investment_plan`. [C6] [C7]

Before Stage 3 starts, `risk_debate_state` must contain exactly these nine fields:

```python
{
    "aggressive_history": str, "conservative_history": str,
    "neutral_history": str, "history": str, "latest_speaker": str,
    "current_aggressive_response": str,
    "current_conservative_response": str,
    "current_neutral_response": str,
    "count": int,
}
```

Fresh Trader entry requires every risk text field empty and `count == 0`; both Stage 3 channels must be absent or `None`. During discussion, `latest_speaker` is empty or one of the three role names, and count is a nonnegative actual integer. The optional nested completed record described in section 8 is added only after the manager; the strict pre-manager guard does not accept that completed dictionary as a fresh debate. [C1] [C7]

## 4. Trader proposal and discussion updates

The structured `TraderProposal` has required `action: TraderAction` and `reasoning: str`; optional `entry_price: float | None`, `stop_loss: float | None`, and `position_sizing: str | None`, defaulting to `None`. Optional numeric normalization drops percentages, ranges, Booleans, placeholders and nonfinite values rather than treating them as valid absolute prices. These remain advisory price/sizing suggestions, not approved quantities. [C8]

The guarded Trader update must contain exactly `messages` and `trader_investment_plan`; `messages` is a one-element list whose message content equals the proposal exactly. The wrapper adds `stage3_control`. `parse_trader_action(text)` removes bold markers, accepts a bare first-line Buy/Hold/Sell or explicit `Action:` / `FINAL TRANSACTION PROPOSAL:` lines, validates every such line, and requires one unique action. Conflicting actions or invalid action values are rejected; words appearing only inside reasoning do not establish direction. [C1]

Each risk update contains only `risk_debate_state`. For the expected role, the current response begins `<Role> Analyst: ` and has a nonblank argument. Count increases by exactly one; the role becomes latest speaker; its argument is appended with a newline to combined history and that role's history; all other risk fields remain unchanged. The wrapper appends the role to `turn_roles` and updates the risk fingerprint. [C1]

Visible-text extraction accepts strings or supported text/output_text blocks and concatenates visible fragments. Reasoning/tool metadata is excluded; malformed or empty visible responses fail with the caller's contract code. Hidden model content is never converted into a debate argument by stringifying its dictionary. [C9]

## 5. Control state v6 and lifecycle

`stage3_control` is an optional whole-value serial state channel. Its exact key set is enforced:

```python
{
    "contract_version": "stage3.control.v6",
    "status": "IN_PROGRESS" | "READY",
    "round_limit": int,
    "trader_action": "Buy" | "Hold" | "Sell",
    "turn_roles": list[str],
    "input_fingerprint": str,
    "proposal_fingerprint": str,
    "risk_fingerprint": str,
    "quality_fingerprint": str,
    "quality_status": dict[str, str],
}
```

Successful Trader commitment creates `IN_PROGRESS` with no turns. Each guarded speech retains that status. No-vote handoff requires exactly `3R` speeches, nonempty history for every role, consistent inputs/action/quality/proposal/risk fingerprints and the recorded Aggressive–Conservative–Neutral sequence; it returns `READY`. In the voting route, finalization updates proposal/action first, and validated voting handoff then marks control READY. READY means Stage 3 processing completed, not business-review clearance or execution approval. [C1] [C4]

The fingerprints freeze identity, research plan, four reports, asset and rendered contexts; full quality metadata including usable provenance; proposal text; and debate state. Every subsequent guarded step checks them. Hashes are consistency checks, not signatures authenticating an untrusted state store.

## 6. Evidence quality and ballot contract

The read-only consumer API includes `quality_statuses(state)`, `report_for_stage3(state, analyst)`, `render_stage3_quality_summary(state)` and `quality_fingerprint(state)`. Valid analysts are `market`, `sentiment`, `news`, `fundamentals`; the graph's upstream social selection maps to sentiment. Effective quality is `ok`, `partial`, `missing` or `unknown`. [C6]

The assessment order is material:

| Input condition | Effective status / model-facing treatment |
|---|---|
| Empty/non-string report, leading failure marker or data sentinel | `missing`; exclude unavailable content |
| Malformed channel/envelope, non-JSON envelope, wrong schema/identity/report copy, invalid status/findings | `unknown`; exclude report |
| Any error finding or producer status `missing` | `missing`; exclude report |
| `CHECK-ERROR` finding | `unknown`; exclude report |
| Valid producer `partial`/`unknown` | Retain with corroboration restriction |
| Valid `ok` envelope containing a warning | Effective `partial`; corroboration restriction |
| Valid clean `ok` envelope | `ok`; available direct evidence |
| Missing per-channel metadata | `unknown`; report remains unverified, rather than healthy |

Nonempty excluded content becomes an `[UNAVAILABLE ...]` model-facing message; a blank report returns an empty string. Original shared report fields remain unchanged. The summary is a consumer warning, not the producer's `render_quality_summary` API or an assertion that all research/debate prose was semantically verified. Repeated claims remain a limitation: direct filtering and evidence-field checks do not prove natural-language provenance. [C6]

`legacy_quality_absent` is true only for absent/`None` quality or an empty dictionary. A supplied malformed channel cannot qualify. Ballots use:

```python
class RiskBallot(BaseModel):
    # Pydantic extra="forbid"
    action: Literal["Buy", "Hold", "Sell"]
    reasoning: str                 # length 1..2400, also nonblank
    evidence_fields: list[str] = [] # maximum 5, no duplicates
```

Allowed evidence fields are the four report keys and `investment_plan`, with nonblank corresponding strings. Missing or excluded reports cannot support a ballot. In metadata/strict processing, Buy/Sell needs at least one cited effective-ok direct report; citing partial/unknown reports also requires a separate ok report and at least two direct report channels. Under compatible policy with genuinely absent metadata, a directional ballot requires at least two available direct report fields and remains `legacy_unverified`; the research plan alone is insufficient. A considered Hold can cite no evidence. Separate channels do not prove independent underlying vendors. [C4]

## 7. Vote state v4, finalization and cost

The exact persisted vote key set is:

```python
{
    "contract_version": "stage3.vote.v4",
    "status": "COLLECTING" | "FINALIZED",
    "evidence_policy": "compatible" | "strict",
    "evidence_mode": "metadata" | "legacy_unverified",
    "weights": dict[str, int],
    "ballots": dict[str, dict],
    "initial_trader_plan": str,
    "basis_fingerprint": str,
    "scores": dict[str, int],       # exactly Buy, Hold, Sell
    "winner": str | None,
    "requires_portfolio_review": bool,
    "final_plan_fingerprint": str,
    "seal": str,
}
```

Collection requires completed debate and control still IN_PROGRESS. The first Aggressive ballot initializes COLLECTING with zero scores, no winner, empty final-plan fingerprint and a seal. Ballot keys form a prefix of Aggressive, Conservative, Neutral; duplicate, premature or reordered ballots fail. Output is one JSON object or one complete JSON code fence, validated without duplicate JSON keys; extra prose is rejected. [C4]

Finalization requires all three ballots. Scores sum fixed role weights for each action; there must be a unique maximum. A tie raises `VOTE_TIE` and cannot become an invented Hold. Finalization adds no model call: it renders the winning action, vote reasoning, evidence mode/quality and review restriction. It retains the original proposal when confirmed; on a direction change it does not inherit its entry/stop/sizing guidance, while preserving the original in `initial_trader_plan`. A matching AI message accompanies the final proposal. [C4]

The vote becomes FINALIZED, receives scores/winner/final-plan fingerprint, and is resealed. Handoff recomputes scores, winner, proposal action/fingerprint and review flag. Review is required for a changed initial direction or any non-ok effective report status. One ordinary completed voting run adds three ballot-generation requests; eligible structured fallback or provider retries can add physical requests. No total-cost reduction or live-model effectiveness is claimed.

## 8. Raw receipt and completed-result preservation

Public receiving signatures are:

```python
read_stage3_portfolio_handoff(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> Stage3PortfolioHandoff

read_stage3_result_handoff(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> Stage3PortfolioHandoff
```

The raw receipt has this complete schema; all fields are present:

```python
class Stage3PortfolioHandoff(TypedDict):
    contract_version: str            # stage3.portfolio_handoff.v1
    stage3_status: Literal["READY"]
    voting_enabled: bool
    company_of_interest: str
    trade_date: str
    asset_type: str
    trader_investment_plan: str
    trader_action: Literal["Buy", "Hold", "Sell"]
    initial_trader_plan: str
    initial_trader_action: Literal["Buy", "Hold", "Sell"]
    requires_portfolio_review: bool
    review_reasons: list[str]
    quality_status: dict[str, str]
    quantity_owner: Literal["stage4"]
    original_quantity_available: Literal[False]
    execution_authorized: Literal[False]
    fingerprints: PortfolioHandoffFingerprints

class PortfolioHandoffFingerprints(TypedDict):
    input: str
    proposal: str
    risk: str
    quality: str
    vote_seal: str | None
```

Review reasons are `direction_changed` and/or `evidence_quality`; vote_seal is None in the no-vote route. [C10]

The pre-manager reader revalidates the correct route using caller-supplied saved configuration. Voting enabled requires a valid finalized vote; disabled rejects every non-None vote. Neither mode can be inferred from a missing vote.

`wrap_portfolio_receiver(node, *, round_limit, voting_enabled, weights=None, evidence_policy="compatible", preserve_handoff=False)` preserves the existing receiver's output/exception contract. With preservation enabled, it deep-copies input, validates post-manager protected values and saves:

```python
risk_debate_state["stage3_handoff"] = {
    "contract_version": "stage3.portfolio_record.v1",
    "receipt": <independent validated raw receipt>,
    "risk_snapshot": <original pre-manager risk dictionary>,
}
```

The manager may set `latest_speaker="Judge"` and its decision outputs, but may not rewrite protected risk history. The completed reader requires the record's exact three keys, validates preserved risk values, reconstructs the original receipt and compares it. Judge state lacking a record fails. The record adds neither another top-level state channel nor another graph node. [C10]

Stage 4's normalized frozen `Stage3Handoff` has fields `contract_version: str`, `stage3_status: str`, `symbol: str`, `trade_date: str`, `asset_type: str`, `direction: str`, `proposal: str`, `risk_summary: str`, `quality_status: str`, `requires_review: bool`, `review_reasons: tuple[str, ...]`, `execution_authorized: bool`, and `source_fingerprint: str`. It is a different shape despite sharing `stage3.portfolio_handoff.v1`: direction is uppercase and quality is aggregated. The `_from_receipt` adapter maps a previously validated raw receipt. These representations must not be interchanged by assuming identical field names. [C11]

## 9. Approval bridge and exact public APIs

Graph helpers use the graph's saved risk/voting settings:

```python
graph.read_stage3_handoff(final_state)
graph.approve_result(final_state, *, snapshot=None, rule=None, limits=None, review=None)
graph.stage3_review_binding(final_state, *, snapshot, rule, limits)
graph.approve_portfolio(final_state, snapshot, rule, limits, *,
                        review_status=None, account_store=None, review=None)
```

The first approval helper returns a separate pure simulated outcome. The last delegates to Stage 4 and can apply an approved outcome to an explicitly supplied local AccountStore. Neither places a broker order. [C12]

```python
stage3_review_binding(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    snapshot: AccountSnapshot, rule: BaselineRule, limits: ApprovalLimits,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> str

approve_stage3_candidate(
    state: Mapping[str, Any], *, round_limit: int, voting_enabled: bool,
    snapshot: AccountSnapshot | None, rule: BaselineRule | None,
    limits: ApprovalLimits | None, review: PortfolioReviewResolution | None = None,
    weights: dict[str, int] | None = None, evidence_policy: str = "compatible",
) -> Stage3ApprovalOutcome
```

Approval additionally requires a completed Judge record, nonblank PM decision and supported rating consistent with the decision text. Mapping is Buy/Overweight→BUY, Hold→HOLD, Underweight/Sell→SELL. A different PM direction adds `portfolio_direction_changed`. [C13]

`AccountSnapshot` contains symbol, currency, Decimal cash/price, integer shares, price_at, account_source, price_source, input_mode, snapshot_id and integer account_version. Approval input records retain all eleven snapshot fields as strings, including cash, shares and price; application compares them before either first application or replay. Legacy approvals without these numerical fields are rejected, rather than silently migrated. [C23] `BaselineRule` contains Decimal alpha_buy/alpha_sell and version; `ApprovalLimits` contains optional Decimal transaction_amount, concentration_weight and cash_reserve_ratio. The bridge requires actual validated objects, a supported stock symbol, normalized symbol match and canonical non-future analysis date. Quote dates must match; intraday timestamps must be zoned, non-future and use the matching UTC date. It does not fetch prices or establish that an external account source is authentic. [C13] [C14]

`PortfolioReviewResolution(status, binding, reviewer, reason)` is a frozen dataclass. Status is exactly CLEARED, PENDING or REJECTED; reviewer and reason must be nonblank. Its SHA-256 binding includes the receipt, rating, PM decision text, past_context, memory_note, full snapshot, rule and limits. Changed inputs invalidate a previous clearance. This binds evidence consistency, not reviewer identity or authorization. [C13]

`Stage3ApprovalOutcome` contains handoff, portfolio_rating, portfolio_action, tuple review_reasons, optional review_binding and ApprovalResult. `to_dict()` converts Decimals to lossless strings. ApprovalResult contains status, action, reference_quantity, approved_quantity, limits, binding_constraints, reason, rule_version, snapshot_id, input_record and account_after. Its enum values are lowercase `approved`, `review_required`, `blocked`. Approved zero quantity is a valid HOLD; unresolved review has no approved quantity and must not be relabeled HOLD. [C13] [C14]

Current Stage 4 integration signature is:

```python
approve_portfolio_state(state, snapshot, rule, limits, *, review_status=None,
                       account_store=None, stage3_config=None, review=None)
```

Integrated state requires saved `round_limit` and `voting_enabled`, optionally weights/evidence_policy. It routes through the Stage 3 approval bridge and rejects a plain review_status string. PortfolioReviewOutcome adds optional trailing review_binding. Direct legacy numerical primitives remain separate; their low-level default CLEARED is not an integrated clearance. [C11] [C15]

## 10. Errors, recovery, reliability and boundaries

`Stage3ContractError(RuntimeError)` exposes `.code`, `.actor`, `.status == "REVIEW"`; its message is `<actor>: <code>`. Representative errors include INPUT_CHANGED, ANALYST_QUALITY_CHANGED, TURN_ORDER_INVALID, RISK_DEBATE_INCOMPLETE, VOTE_TIE, VOTE_BASIS_CHANGED, VOTE_FINAL_PLAN_CHANGED and PORTFOLIO_HANDOFF_RECORD_CHANGED. They describe processing/review failures, not investment ratings. [C1] [C4] [C10]

Invalid Stage 3 receiving state propagates its contract error. Missing/invalid numerical inputs return blocked outcomes; unresolved or mismatched review returns review_required; malformed or rejected review returns blocked. An omitted required review becomes PENDING. No blocked/review-required result supplies executable quantity or account_after. [C13]

Committed speeches and ballots survive compatible checkpoint resume; a request that failed before commitment can be repeated. Changed protected data or saved settings cannot be silently reused. Provider/runtime exceptions propagate through node wrappers. Structured fallback is allowed only through the shared helper's recognized unsupported/schema cases; timeout/auth/network/rate-limit/unknown failures do not become successful free text or default Hold. The PM records one actual structured-to-text fallback switch; business HOLD, reduced quantity and review-required outcomes are not technical fallbacks. [C16]

Approval emits a separate `portfolio_approval` event carrying only its status. Existing audit records count attempts/statuses independently of advisory run success and technical fallback. A successful advisory run can coexist with blocked numerical approval; audit success never authorizes execution. [C13] [C17]

AccountStore is opt-in local persistence with locking, versions, full duplicate-request identity and rollback after failed saves. It is not a durable external-account transaction service. The two numerical concerns documented in the earlier review are repaired in the checked implementation:

- First application and replay validate cash, shares and price together with the eight prior identity/source fields. The previously reproduced 22-share approval cannot be applied to a same-identity substituted snapshot whose fresh approval permits 14 shares, even if the computed after-state matches. Missing, typed-numeric, blank or mismatched numerical record fields are rejected before ledger mutation. [C18] [C23] [C24]
- The BUY concentration candidate uses the exact floor of `w * (C / p + q) - q`, clamped to zero, where `w` is the supplied concentration limit, `C` cash, `p` price and `q` current shares. An upward-rounded local estimate safely detects zero-share cases before exact Fraction construction, and common cash/price exponents are cancelled. The caller's Decimal context is unchanged; other approval arithmetic retains its existing Decimal behavior. This repairs the concentration boundary without claiming all arithmetic uses exact rationals. [C25] [C26]

The review records explicit test approval before these repairs and separate source-owner acceptance still pending. Existing public signatures and Stage 3 state channels are unchanged. Future-review returns remain signed price-change calculations; alpha equals raw return without benchmark input, and explicit zero fill is HOLD. [C19] [C20]

## 11. Reconciliation with the ZIP and current verification

| Reference statement or boundary | Checked Stage 3 interpretation |
|---|---|
| Stage 1 interface permits owner-controlled quality consumption | Stage 3 implements its own read-only adapter and evidence restrictions, preserving original reports and producer ownership |
| Stage 1 requirements distinguish quality status from investment direction and runtime failure | Kept: unknown is not healthy; missing evidence cannot become a directional premise; terminal runtime failure is not Hold |
| Stage 4 interface says real control/vote schema is not consumed | Historical snapshot: current integrated reader and saved-config route consume and revalidate that schema |
| Stage 4 requirements S4-REQ-009 labels integration Open | The receiving/approval adapter now exists; this does not establish complete authenticated DecisionRecord/ReviewRecord infrastructure or owner sign-off |
| Stage 4 interface pipeline lacks stage3_config/review/review_binding | Current APIs add these while preserving legacy primitives |
| Stage 4 requirements describe only existing-share SELL cap | Current engine also applies transaction-amount caps to SELL; Stage 4 retains calculation ownership |
| Stage 4 interface describes simple duplicate equality | Current first application and replay bind all eleven snapshot fields; duplicate identity and failed-save rollback are preserved. Legacy unbound approvals are rejected |
| Earlier Stage 3 research draft identifies concentration-rounding escape | Repaired: the checked implementation floors the exact concentration share bound; public signatures and caller Decimal context remain unchanged |
| Stage 4 future review treats supplied quantity as ACTUAL | Current code treats explicit zero fill as HOLD and rejects fill above approved quantity |

Fresh documentation-refresh checks of the `c2ef4a3` source recorded **2,683 passed, 4 skipped, 21 warnings and 108 subtests passed in 36.52 seconds** for the full offline suite. Ruff with no cache, export checks, central registry validation (48 requirements), module registry validation (18 Stage 3 requirements), permissions against master `f249cfb`, test-approval and semantic gates passed. Windows UTF-8 mode and temporary directories outside the user profile were used.

The existing local `.venv` is Python 3.14.8 with `include-system-site-packages=true`. Its `pip check` reports four inherited conflicts: nanodb/PyYAML, label-studio/openai, label-studio/pytz and torch/setuptools. This fresh environment is therefore not a clean dependency certification. The review memo separately records an isolated repair environment with clean dependency consistency; that historical environment must not be conflated with this current local check. [C20]

[PR #25 CI run 44137227262](https://github.com/fall525/TradingAgents-GroupProject37/actions/runs/44137227262) for `c2ef4a3` failed at the AI-use log gate. Earlier static, export, schema, test-approval and semantic steps passed; subsequent permission, offline-test and CLI steps were skipped. The workflow selects Python 3.13, but remote regression acceptance is not established by this run and no unobserved remote test count is claimed. [C21]

The earlier v1.0 research snapshot at `6cf80b6` recorded 2,643 passes, four skips and an older successful CI run. Those results predate the forty added repair cases and are historical, not current-head acceptance evidence.

The central registry now has **48 unique entries: 30 upstream and 18 Stage 3**, with six conflicting Stage 3 aliases remapped during integration. The Stage 3 integration ADR remains proposed for source-owner review; the separately accepted Stage 4 boundary ADR does not supply that acceptance. [C22] [C27]

Current repair/integration AI-use entries use the required OpenCode agent and designated CityU model, and the shared log checker passes for the current log. Earlier cleanup metadata and historical delivery-manifest fields are not independent proof of provider provenance or regenerated package evidence. Test approval and implementation authorization do not establish final source-owner acceptance or approval to merge into master. [C20]

## 12. Pinned implementation evidence

All numbered source citations are pinned to the checked full commit. The companion supplies the detailed requirement-to-test mapping.

- [C1] Guard contracts; [C2] graph wiring; [C3] configuration; [C4] ballots and voting.
- [C5] checkpoint identity; [C6] quality consumer; [C7] shared state; [C8] typed proposal; [C9] visible text.
- [C10] raw/completed receipt; [C11] normalized Stage 4 adapter; [C12] graph-facing approval; [C13] bound review bridge.
- [C14] numerical types/approval; [C15] integrated pipeline; [C16] shared structured fallback; [C17] audit event handling.
- [C18] account store; [C19] future review; [C20] review evidence and repairs; [C21] CI; [C22] proposed Stage 3 ADR.
- [C23] full numerical input record; [C24] first-application/replay regressions; [C25] exact concentration calculation; [C26] precision regressions; [C27] integrated requirement index.

[C1]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_guard.py#L25
[C2]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/graph/setup.py#L148
[C3]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/default_config.py#L15
[C4]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_voting.py#L33
[C5]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/graph/trading_graph.py#L146
[C6]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_quality.py#L26
[C7]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/state.py#L10
[C8]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/schemas.py#L150
[C9]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/message_content.py#L10
[C10]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_portfolio.py#L22
[C11]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/handoff.py#L56
[C12]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/graph/trading_graph.py#L295
[C13]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/stage3_approval.py#L38
[C14]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/approval.py#L18
[C15]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/pipeline.py#L84
[C16]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/agents/structured.py#L27
[C17]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/cli/audit.py#L138
[C18]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/account.py#L118
[C19]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/review.py#L45
[C20]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/stage03/governance/review-memo.md#L59
[C21]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/.github/workflows/ci.yml#L32
[C22]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/architecture/adr/003-stage3-integration.md#L3

[C23]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/approval.py#L333
[C24]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_stage4_account_review_boundaries.py#L344
[C25]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/src/tradingagents/portfolio_review/approval.py#L51
[C26]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/test/offline/test_portfolio_approval_boundaries.py#L187
[C27]: https://github.com/fall525/TradingAgents-GroupProject37/blob/c2ef4a350c1c0fbaebb8380e378c23f28d6810c1/docs/architecture/trace-matrix.md#L67
