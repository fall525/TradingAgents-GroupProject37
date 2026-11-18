# Stage 3 Interface Checklist

Stage 3 owner: CUN Zhuohong

Student ID: 60580313

## 1 Ownership

| Surface | Writer | Stage 3 action |
| --- | --- | --- |
| Four original reports | Report producers | Read filtered views, preserve originals |
| `analyst_quality` declaration, `_merge_analyst_quality`, subgraph output key | Report producer only | Consume, do not declare or implement again |
| `investment_plan` and carried `investment_debate_state` | Research team | Read the plan, preserve the rest |
| `trader_investment_plan` | Trader and deterministic finalizer | Write only the current advisory candidate |
| `risk_debate_state` before handoff | Sequential risk roles | Append complete validated updates |
| `stage3_control`, `stage3_vote` | Stage 3 only | Add these two shared channels |
| `final_trade_decision`, `final_rating` | Portfolio Manager | Never write from Stage 3 |
| Verified account, price and approved quantity | Downstream approval implementation | No inferred or manufactured values |
| Timeout, retry, basic audit and helper records | Shared runtime | Preserve signatures and terminal exceptions |

## 2 Stage 2 to Stage 3

Required nonempty strings are `company_of_interest`, `trade_date` and `investment_plan`. All four report fields must exist as strings, although their contents may be empty. The initial risk dictionary must contain every field listed in the main specification, with empty text and a zero count. Fresh entry does not accept an existing control or vote record.

The research plan remains the existing rendered five-tier Recommendation, Rationale and Strategic Actions text. A procedural research Hold does not force the Trader to choose Hold. Stage 3 does not need `research_state` or a separate research-verification object.

Optional `asset_type` defaults to stock. Optional instrument and portfolio context default to empty strings. Supplied values must remain strings. Missing account context is unknown, with no assumption about holdings or cash.

Quality is read as `state.get("analyst_quality", {})`. Canonical analyst names are market, sentiment, news and fundamentals. Envelope identity uses schema version, analyst, symbol, analysis boundary and the exact report copy. Status values are ok, partial, missing and unknown. Error severity is in `findings[].severity`. Report-level errors exclude the entire direct report. Warnings require corroboration.

The compatibility mode applies only when quality is absent, null or an empty dictionary. A direction then needs different available report fields and remains unverified. Supplied malformed metadata cannot use the compatibility path. The Stage 3 local renderer is the only quality summary appended by this module.

## 3 Node updates

| Callable | Additional input condition | Allowed update |
| --- | --- | --- |
| Wrapped Trader | Fresh risk, control and vote state | Proposal, one matching message and control |
| Wrapped risk role | Expected role and consistent frozen state | Full risk dictionary and control |
| Vote collector | All risk rounds complete, correct ballot order | Vote dictionary only |
| Vote finalizer | Complete valid ballot collection | Candidate, one message, finalized vote and matching control |
| Handoff | Complete discussion and valid matching voting state when enabled | Control status READY |

Factories retain `(llm)`. Roles speak Aggressive, Conservative and Neutral. Ordinary nested dictionaries are replaced as complete values. They are not independent parallel channels.

## 4 Stage 3 to Stage 4

### 4 1 Direct call validation

The normal graph enforces committed handoff and receiving validation. A direct caller first executes the matching handoff node and merges its returned control update into full state, then uses this reader without another model request. Do not set READY manually or pass only the receipt to the manager.

```python
from tradingagents.agents.stage3_portfolio import read_stage3_portfolio_handoff

handoff = read_stage3_portfolio_handoff(
    state,
    round_limit=config["max_risk_discuss_rounds"],
    voting_enabled=config["stage3_voting_enabled"],
    weights=config["stage3_vote_weights"],
    evidence_policy=config["stage3_evidence_policy"],
)
```

Use the pre-manager state with its matching configuration for this original reader. Completed state retains receipt and risk_snapshot under risk_debate_state["stage3_handoff"] with record version stage3.portfolio_record.v1. Use read_stage3_result_handoff() or graph.read_stage3_handoff() after the manager returns or after JSON reload. These entry points revalidate the preserved boundary.

### 4 2 Complete handoff read list

| Field | Required condition | Meaning |
| --- | --- | --- |
| `trader_investment_plan` | Nonempty, supported explicit action | Current advisory candidate |
| `risk_debate_state.history` | Complete validated sequence | All risk reasoning |
| Per-role risk histories and current responses | Present and nonempty at completed handoff | Preserve the three viewpoints |
| `stage3_control.contract_version` | Current control version | Interpret the correct schema |
| `stage3_control.status` | READY after the handoff node | Processing complete |
| `stage3_control.quality_status` | Canonical report map | Effective evidence restrictions |
| `stage3_vote.status` | FINALIZED when voting enabled | Ballots and deterministic finalization complete |
| `stage3_vote.winner`, `scores`, `weights`, `ballots` | Internally consistent | Inspect the counted result |
| `stage3_vote.initial_trader_plan` | Retained in voting mode | Original textual proposal for comparison |
| `stage3_vote.requires_portfolio_review` | Read explicitly | Changed direction or incomplete quality |
| `stage3_vote.evidence_policy`, `evidence_mode` | Match runtime configuration | Distinguish metadata and legacy evidence |
| Research plan, reports and available quality | Original values preserved | Trace the decision basis |

Direct receiving wrappers retain completed evidence only when `preserve_handoff=True`. The normal graph enables it. The main specification lists every nested control, vote and risk field and its type. A direct consumer must validate the full contract rather than checking only that a status string exists.

### 4 3 Continuation outcomes

Healthy, unchanged and complete input can enter advisory portfolio judgment. Unknown or restricted evidence requires downstream review. Changed direction requires review and invalidates inherited entry, stop and sizing guidance. Ties or malformed state cannot enter the manager route.

With voting disabled, any non-None vote record is rejected. The receipt derives the review requirement from effective quality. With voting enabled it also retains the original proposal and direction-change requirement. The receipt provides the same review surface in both modes. Continuing advisory judgment does not resolve an execution restriction.

### 4 4 Execution inputs still required

The interface supplies no guaranteed integer requested shares, account snapshot or verified market quote. Free-text `position_sizing` cannot substitute for those inputs. A downstream execution path must pause when they are absent or unvalidated.

The receipt declares Stage 4 quantity ownership. Stage 4 calculates quantity and handles required business review. Direction changes invalidate old guidance. The returned reference quantity belongs to the current Portfolio Manager direction. A separate original-direction benchmark is a receiving-application calculation under a rule frozen before outcomes. Missing rules or snapshots prevent numerical comparison.

graph.approve_result() validates the completed result, explicit snapshot, rule, limits and bound review before returning a simulation. graph.approve_portfolio() uses the same strict checks and can also save an approved change through a supplied local AccountStore. The graph passes trusted run settings. Direct approve_portfolio_state() callers pass stage3_config separately. A plain review-status string cannot clear an integrated Stage 3 restriction. The binding covers manager text, memory context and full numerical inputs.

## 5 Shared runtime contract

Shared helper signatures remain unchanged. Explicit unsupported capability, an empty result or recognized Schema and output-parser failure can switch to text once and record one fallback. Timeout, authentication, rate-limit, network, provider-unavailable and unknown runtime failures propagate without a text attempt. A failed call does not become Hold.

The supplied baseline implements `llm_timeout_seconds`, validated environment configuration and factory forwarding. It limits individual requests rather than the whole Graph. Stage 3 retains the shared timeout and retry policies and adds no independent timer or application retry.

Shared statistics provide audit snapshots and usage coverage. The CLI owns the persistent `AuditSession`. Direct Python API calls do not automatically create CLI audit files. Business Hold and review restrictions remain outside basic technical fallback counting.

The Portfolio Manager retains its local text branch and records one eligible switch before its text call. Runtime SDK failures are classified without entering parse recovery. Approval statuses appear in a separate optional audit block when an active audit scope observes them.

## 6 Merge check

Keep the report producer's quality declaration, reducer and export key exactly once. Keep research-owned optional fields. Add the two Stage 3 state fields, wrappers, routing and configuration without replacing another module's shared-file changes. Run the complete offline suite and actual integration-branch CI.

Joint validation runs the producer, research, portfolio and runtime implementations on the same branch. Approval checks cover calculated quantity and enforcement of unresolved business review.
