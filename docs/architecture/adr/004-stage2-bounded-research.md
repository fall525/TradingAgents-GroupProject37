# ADR-004: Stage 2 Bounded Deterministic Cross-Round Research and Isolated Manager Validation

| | |
|---|---|
| Status | Accepted (2026-11-20; IDs aligned to `origin/master` @ `6196d6c`) |
| Decision owner | Stage 2 (dengrui) + Stage 1/3/5 interface review |
| Related requirements | REQ-FR-033..037, REQ-INV-027..032, ARCH-EA-004, REQ-COST-004, REQ-SEC-002 |
| Code baseline | `dev/dengrui` @ `b6d1c6b` (merged via PR #31 `f6feb90`; `origin/master` @ `6196d6c`) |

## 1. Context

The baseline Bull/Bear debate feeds raw conversation history back into every researcher turn without consuming Stage 1 `analyst_quality`, without filtering future-dated passages or verifying numeric claims, and without validating Research Manager output before handing `investment_plan` to Stage 3.

Stage 2 must preserve strict cross-stage boundaries:
- Read Stage 1 reports and `state["analyst_quality"]` strictly read-only without redefining Stage 1's merge reducer or subgraph export whitelist (ADR-002).
- Keep `research_enabled=False` (default) backwards-compatible with baseline node signatures, return keys, and legacy prompt flow.
- Hand off a valid, public three-section `investment_plan` (`Recommendation`, `Rationale`, `Strategic Actions`) to Stage 3 without leaking internal Stage 2 Manager fields or declaring Stage 3 state keys (`stage3_control`, `stage3_vote`).
- Propagate provider runtime exceptions fail-closed to Stage 5 while logging technical fallback only on eligible structured-output incompatibility (ADR-006).

## 2. Alternatives

| Option | Approach | Pros | Cons |
|---|---|---|---|
| A | Prompt-only free-text debate with full history replay | Zero new state or schema code | Unbounded prompt growth; no deterministic quality, lookahead, fact, or disposition enforcement |
| **B (chosen)** | Deterministic `shared_brief` + independent structured openings + bounded cross rounds (`<=2`) with deterministic linked-excerpt prompts + isolated internal `EnhancedResearchPlan` + 1 repair / programmatic Hold | Bounded LLM calls and prompt context; deterministic evidence and disposition gates; preserves Stage 3 public contract and `research_enabled=False` baseline | Fixed cross-round cap (no adaptive convergence early-stop); `research_state` stays in memory rather than final run JSON |
| C | LLM-driven adaptive convergence + global semantic deduplication + crash-resumable exactly-once execution | Potentially fewer turns on clear cases; full crash resume | High orchestration complexity and live-calibration cost prior to offline contract freeze |

## 3. Decision

Adopt **Option B** with the following architectural mechanisms and explicit human-approved design choices:

1. **Additive wiring only (`ARCH-EA-004`)**:
   - `src/tradingagents/agents/state.py`: add optional `research_state: NotRequired[dict]`.
   - `src/tradingagents/graph/conditional_logic.py`: route enhanced Bull/Bear openings and bounded cross rounds (`research_max_cross_rounds`, default `2`) using `research_state` and `expected_actor`, keeping legacy `max_debate_rounds` limited to `research_enabled=False`.
   - `src/tradingagents/graph/trading_graph.py`: fold `RESEARCH_SCHEMA_VERSION` into the checkpoint signature when `research_enabled=True`.
2. **Pre-LLM snapshot reuse rejection (`REQ-INV-029`)**: when `bull_researcher.py` or `bear_researcher.py` receives a non-`None` `research_state`, `validate_research_state` verifies schema version, ticker, trade date, `snapshot_id`, top-level and `shared_brief` evidence copies, and current quality eligibility prior to any model call, raising `ValueError` on incompatibility.
3. **Deterministic quality precedence & lookahead masking (`REQ-INV-027`, `REQ-SEC-002`, `REQ-INV-028`)**: `quality.py` classifies readable `severity=error` findings as `excluded` (even when preceded by malformed findings), explicit envelope identity mismatches (`schema_version==1.0`, `analyst`, `symbol`, `trade_date`, byte-exact `report_md`) as `excluded`, missing metadata or unreadable findings as `unverified`, and `partial` as `supporting` only. `research_state.py` masks future-dated passage spans in original report coordinates before excerpt selection.
4. **Schema isolation & Stage 3 compatibility (`ARCH-EA-004`, `REQ-INV-030`)**: keep a single `_ClaimsEnvelope` (with optional `responses`) in `research_support/claims.py` so Stage 3 replay test doubles continue matching the shared researcher schema; keep `EnhancedResearchPlan` and `ManagerDisposition` private inside `src/tradingagents/agents/research_support/manager_plan.py` rather than shared `src/tradingagents/agents/schemas.py`.
5. **Bounded Manager repair & fail-closed runtime boundary (`REQ-INV-030`, `REQ-INV-031`)**: `research_manager.py` executes at most 2 LLM calls (initial + 1 repair on content error), normalizes CRLF/CR before heading checks, emits programmatic Hold after a second content failure (never recorded as technical fallback), and propagates runtime exceptions unchanged.

### 3.1 AI Context Engineering Design (Required Context Governance)

- **Layered Context Structure (per cross-round / Manager turn)**:
  1. **Identity & Role**: Bull Researcher, Bear Researcher, or Research Manager system/role prompt.
  2. **Standing Constraints**: Stage 1 `render_quality_summary(state)` limitations (injected once per base enhanced prompt) and structured claim/plan schema rules.
  3. **Retrieved / Grounded Knowledge**: Per-claim literal excerpts resolved strictly via each displayed claim's `evidence_ids` from `shared_brief` (never dumping the full `shared_brief` or inventing text for unknown IDs).
  4. **Resumable State (Deterministic Summary)**: Own accepted claims, opponent's newly accepted claims, frozen opposing claim `assignments` (`high -> medium -> low`, discovery order), pending high-priority claim IDs, and valid evidence IDs.
  5. **Current Task**: Produce up to `3` new claims (`<=600` chars) plus `agree`/`oppose`/`unresolved` assignment responses, or for Manager produce dispositions for every high-priority accepted/unresolved claim plus a directionally consistent plan.
  *(Excluded from prompt and retained only in `research_state` for audit: raw `investment_debate_state.history`, `original_reply`, rejected claims, and duplicates.)*
- **Assembly Pipeline**:
  `Filter Quality & Identity -> Mask Future Passages -> Extract Structured Claims (1 LLM call) -> Deterministic Fact Check -> Conservative Deduplicate (stance + evidence_ids + normalized text keeping operators/units/permille) -> Prioritize (high > medium > low, discovery order) -> Apply Per-Turn/Round Budget Caps -> Compact (replace raw history with deterministic summary + linked excerpts) -> Assemble Turn Prompt`.
- **Budget Caps & Compaction Threshold**:
  - `research_max_new_claims_per_turn = 3`
  - `research_max_claim_chars = 600`
  - `research_max_cross_rounds = 2` (after 2 independent openings)
  - `research_max_assigned_claims_per_round = 3`
  - Manager total LLM call budget `<= 2`
  - **Compaction threshold**: Activated deterministically on 100% of cross-round turns (raw debate transcript is never re-fed in enhanced cross rounds).
- **Constraint Re-Injection Policy After Compaction**:
  On every cross-round and Manager turn, standing Stage 1 quality limits (`render_quality_summary(state)`), frozen round assignment targets, and the complete set of high-priority Manager disposition targets (`manager_requirements.disposition_claim_ids`) are deterministically re-injected from `research_state` so compaction never drops safety or evidence constraints.

## 4. Rationale

- Validating reused `research_state` at the researcher entry points rather than inside `build_research_state` isolates new snapshot creation from reuse gating with minimal surface change.
- Classifying explicit Stage 1 identity conflicts as `excluded` (while keeping missing metadata as `unverified` and readable `error` highest priority) prevents silent cross-ticker/cross-date envelope reuse.
- Linking only each displayed claim's `evidence_ids` to brief excerpts prevents cross-round context bloat and stops irrelevant report sections from leaking into later turns.

## 5. Consequences

- **Positive**: At `b6d1c6b` (PR #31 `f6feb90`), 392 Stage 2 offline tests and 2,951 full offline tests pass with Ruff clean; Stage 1, Stage 3, and Stage 5 handoffs pass cross-stage integration tests.
- **Constraints**: Stage 2 never modifies Stage 1 reports or `analyst_quality`, never writes `stage3_control`/`stage3_vote`, and keeps `research_enabled=False` as default.
- **Merge note**: `agents/state.py`, `graph/conditional_logic.py`, and `graph/trading_graph.py` are shared with Stage 1, Stage 3, and Stage 5; all stages' additive fields and hooks must remain intact.

## 6. Reopen Conditions

1. Team approves adaptive convergence-based early stopping or global cross-round semantic deduplication (`DEBT-012`).
2. Stage 5 extends `run_audit.json` to persist `research_state` or introduces a whole-run global deadline (`DEBT-012`, `DEBT-014`).
3. Crash-resumable automatic checkpoint recovery and external-call idempotency are promoted into scope (`DEBT-012`).
4. Frozen baseline comparisons (`DEBT-011`) show Stage 2 token or latency overhead exceeds agreed targets.
