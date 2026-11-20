# Stage 3 to Stage 4 Handoff Interface

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## 1 Responsibilities

Stage 3 supplies a validated trading candidate, the complete risk discussion and the evidence needed to receive that result. The Portfolio Manager makes the final advisory judgment. Stage 4 calculates stock quantity, resolves required business review and handles any local simulated account update.

| Item | Contract |
| --- | --- |
| Requested shares | Stage 3 supplies no structured integer share request |
| Quantity owner | The receipt declares quantity_owner as stage4 |
| Original quantity | original_quantity_available is False |
| Account and quote | Supplied explicitly by the receiving application |
| Approval authority | The receipt keeps execution_authorized as False |
| Broker execution | Outside these advisory and local simulation interfaces |

The original Trader text remains available. A comparison quantity for that original direction is calculated under a rule fixed before future outcomes. It must not be labelled the Trader's actual requested shares. When risk voting changes direction, old entry, stop and sizing guidance does not carry into the new candidate.

## 2 Receive and validate the result

The normal graph runs Stage 3 Handoff before Portfolio Manager. The pre-manager reader requires committed READY and validates the complete state with the saved run settings.

```python
from tradingagents.agents.stage3_portfolio import read_stage3_portfolio_handoff

receipt = read_stage3_portfolio_handoff(
    pre_manager_state,
    round_limit=config["max_risk_discuss_rounds"],
    voting_enabled=config["stage3_voting_enabled"],
    weights=config["stage3_vote_weights"],
    evidence_policy=config["stage3_evidence_policy"],
)
```

When voting is enabled, the matching ticket must be FINALIZED. When voting is disabled, stage3_vote must be absent or None. An empty dictionary is rejected. Discussion ending or a manually assigned status does not replace validation.

The independent Stage 3 receipt contains the following fields. It does not replace AgentState.

| Receipt field | Type and meaning |
| --- | --- |
| contract_version | String fixed to stage3.portfolio_handoff.v1 |
| stage3_status | String READY after validation |
| voting_enabled | Boolean from the saved run settings |
| company_of_interest | Instrument identity string |
| trade_date | Analysis-boundary string |
| asset_type | Stock or crypto context, with stock required by numerical approval |
| trader_investment_plan | Current candidate text |
| trader_action | Current Buy, Hold or Sell action |
| initial_trader_plan | Original Trader proposal |
| initial_trader_action | Original Buy, Hold or Sell action |
| requires_portfolio_review | Boolean restriction flag |
| review_reasons | List of applicable direction_changed and evidence_quality reasons |
| quality_status | Effective-quality dictionary keyed by analyst |
| quantity_owner | String stage4 |
| original_quantity_available | Boolean False |
| execution_authorized | Boolean False |
| fingerprints | Dictionary containing input, proposal, risk, quality and vote_seal |

vote_seal is None when voting is disabled.

The Stage 4 adapter converts the validated receipt into its existing Stage3Handoff object.

| Stage 4 field | Source or interpretation |
| --- | --- |
| contract_version, stage3_status | Validated receipt values |
| symbol | company_of_interest |
| trade_date, asset_type | Validated receipt values |
| direction | Uppercase trader_action |
| proposal | trader_investment_plan |
| risk_summary | Completed risk history |
| quality_status | ok only when all supplied effective statuses are ok, otherwise review |
| requires_review | requires_portfolio_review |
| review_reasons | Validated reasons as a tuple |
| execution_authorized | False |
| source_fingerprint | Digest of the complete validated Stage 3 receipt |

Stage3Handoff.to_dict() also exposes fingerprint as the source_fingerprint value. This adapter digest does not replace the full Stage 3 state checks.

The normal receiver uses preserve_handoff=True. It stores a stage3.portfolio_record.v1 record under risk_debate_state["stage3_handoff"] with the validated receipt and original risk_snapshot. After judgment, the receiver checks the protected evidence and history again. Direct wrappers must enable the same retention option.

Use read_stage3_result_handoff() for a completed result or a JSON-reloaded state log. graph.read_stage3_handoff(final_state) is the graph entry point. Numerical approval additionally requires a completed manager result. A receipt read alone does not establish that judgment.

Control remains stage3.control.v6 and voting remains stage3.vote.v4. The layout marker is stage3=portable-state-v6 with stage3_checks=interop-v2. Saved settings distinguish compatible pending work.

## 3 Choose the approval entry

| Entry | Return value | Account effect |
| --- | --- | --- |
| graph.approve_result() | Stage3ApprovalOutcome | Returns a simulation only |
| graph.approve_portfolio() | PortfolioReviewOutcome | Can apply an approved result to a supplied AccountStore |

Both integrated graph entries validate the completed Stage 3 evidence and the same bound review. The advisory rating stays unchanged. The manager's Buy and Overweight map to BUY, Hold maps to HOLD, and Underweight and Sell map to SELL. Missing or conflicting ratings do not produce approval.

```python
outcome = graph.approve_result(
    final_state,
    snapshot=snapshot,
    rule=rule,
    limits=limits,
    review=review_record,
)
```

Use the Stage 4 entry when the caller also wants the optional local account application.

```python
outcome = graph.approve_portfolio(
    final_state,
    snapshot,
    rule,
    limits,
    review=review_record,
    account_store=account_store,
)
```

The graph passes its trusted saved Stage 3 settings. A direct approve_portfolio_state() call must pass stage3_config with round_limit and voting_enabled, plus weights and evidence_policy when configured. Those settings come from the run, not from the state payload. The legacy low-level Stage 4 interface remains available for its own inputs and is not a substitute for validating an integrated Stage 3 result.

## 4 Resolve business review

A risk restriction or a Portfolio Manager direction different from the candidate requires review. With clean evidence and unchanged direction, the review record may be omitted and the bridge uses NOT_REQUIRED. An explicit pending review still pauses approval.

Obtain the binding for the inputs that the reviewer will assess.

```python
binding = graph.stage3_review_binding(
    final_state,
    snapshot=snapshot,
    rule=rule,
    limits=limits,
)
```

PortfolioReviewResolution contains status, binding, reviewer and reason. Status is CLEARED, PENDING or REJECTED. Reviewer and reason are nonblank. A plain CLEARED string cannot clear an integrated Stage 3 restriction.

The binding covers the receipt, manager rating and decision text, past context, memory note, full snapshot, rule and limits. The receiving application's authorized review process supplies the disposition. Stage 3 does not resolve business review by ending another discussion round.

| Review state | Outcome |
| --- | --- |
| Required but unresolved | review_required with no approved quantity |
| Explicitly rejected | blocked |
| Cleared with a matching binding | Continue to numerical approval |
| Evidence or numerical inputs changed | Review the new inputs again |

Protected Stage 3 changes require a new valid handoff. A changed manager decision, memory context, snapshot, rule or limit invalidates the old binding. Do not create a new binding merely to reuse an old decision.

The binding detects inconsistent inputs. It does not authenticate a hostile caller that replaces all state and review evidence together. Review authority and trusted storage remain receiving-application responsibilities.

## 5 Account price and quantity inputs

The caller supplies AccountSnapshot, BaselineRule and ApprovalLimits. Values are not extracted from model prose.

| Snapshot field | Requirement |
| --- | --- |
| symbol, currency | Nonblank identities, with symbol matching the candidate |
| cash | Finite nonnegative Decimal |
| shares | Nonnegative integer stock holdings, excluding Boolean |
| price | Finite positive Decimal in the declared currency |
| price_at | Explicit calendar boundary or timezone-aware timestamp |
| account_source, price_source | Nonblank provider labels |
| input_mode | simulated or historical |
| snapshot_id | Frozen-input identifier |
| account_version | Nonnegative integer, excluding Boolean |

Cash, quote price and monetary limits use one declared currency. The provider verifies or converts those values before approval. This interface does not perform currency conversion.

The quote must match the analysis date. An intraday timestamp includes its timezone and is compared after UTC conversion. Invalid or future boundaries are rejected. Rule and limit validation also applies to directly constructed dataclasses.

Missing or invalid structured inputs produce blocked approval without a fabricated quantity. Valid inputs can produce zero approved shares. That result is approved as HOLD with unchanged account values and no account-version increment. It is different from a paused or blocked result.

The returned reference_quantity uses the current Portfolio Manager direction before additional limits. It is not a quantity requested by the initial Trader. Transaction-amount limits constrain both buying and selling.

The concentration share cap uses the exact supplied decimal values, so a limit just below a share boundary cannot round up to permit that share. This calculation does not change the caller's Decimal context.

## 6 Local account application and future review

AccountStore is an optional local simulation ledger. It applies only approved results and checks snapshot identity, duplicate requests and account versions. The account application result is separate from the advisory decision. No broker order is sent.

Approval input_record contains all eleven AccountSnapshot fields as strings, including cash, shares and price. Before a first application or replay, AccountStore requires them to match the supplied snapshot. Matching identifiers and a matching after-state do not permit a different numerical basis. An older approval without the numerical fields is rejected; obtain fresh approval for the current snapshot rather than reusing that result. Existing stored requests must also retain their matching bound identity for idempotent replay; reapproval does not authorize a duplicate write.

Retain the complete account and quote snapshot, rule, limits, receiving evidence and accepted review. The approval provenance and account-after ledger are not full copies of those inputs.

FutureRunReview classifies reviewed outcomes as Actual, Reference or HOLD. graph.record_future_review() sends an accepted review outcome to the existing memory log. The helper does not calculate a separate initial-Trader quantity benchmark or genuine benchmark-relative alpha. Its stored alpha_return currently follows its signed per-unit raw return. Any further comparison needs an explicit benchmark calculation.

## 7 Fallback and audit

The Portfolio Manager keeps risk_debate_state, final_trade_decision and final_rating. Its eligible structured-to-text branch records one fallback before the text call. The same switch is not also recorded through a second helper.

Timeout, authentication, rate-limit, network and provider failures keep their technical failure path. They do not become a fabricated Hold. A completed REVIEW result remains distinct from an escaping exception.

Inside an active audit scope, the portfolio approval summary records returned approval statuses separately from technical fallback and advisory outcome. It does not copy raw account or review inputs into that summary. Direct Python calls use an explicit audit scope when durable CLI audit files are required.
