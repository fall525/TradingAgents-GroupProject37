# Candidate Evaluation Table

> Justifies the chosen architecture against rejected alternatives (course D2 item 8). This table covers the key structural decision of Stage 1: how analyst quality data is delivered downstream.

## 1. Decision Problem

The four analysts are **parallel subgraphs** (`output_schema` is an export whitelist). The quality envelope must reach the parent state, downstream, and audit. Choose one wiring approach.

## 2. Candidates

| ID | Approach | Summary |
|---|---|---|
| A | **Additive state key + subgraph whitelist** (chosen) | Add an `analyst_quality` field + merge reducer; add one whitelist key |
| B | In-process registry | Store envelopes keyed by `(ticker, date)`; no state change |
| C | Parent-graph wrapper invoking the subgraph manually | Read the subgraph's full return in the parent and write state manually |

## 3. Evaluation Dimensions and Weights

| Dimension | Weight | Description |
|---|---|---|
| Durability / resumability | 0.25 | Persists with checkpoint; available after resume |
| Layer boundaries / invasiveness | 0.25 | Preserves module boundaries; change size |
| Parallel safety | 0.15 | Four concurrent writers without lost updates |
| Testability | 0.15 | Easy to assert with offline tests |
| Downstream usability | 0.10 | Cost for downstream to read/inject |
| Implementation complexity | 0.10 | Lifecycle, thread safety, error handling |

Scores 1-5 (5 best).

## 4. Scores

| Dimension | A | B | C |
|---|---|---|---|
| Durability / resumability | **5** | 2 | 4 |
| Layer boundaries / invasiveness | 4 (two additive edits) | **5** | 2 (parent-graph wiring) |
| Parallel safety | **5** (reducer) | 4 (needs a lock) | 3 |
| Testability | **5** | 4 | 3 |
| Downstream usability | **5** | 4 | 3 |
| Implementation complexity | 4 | 2 (registry lifecycle/threading/cleanup) | 2 |
| **Weighted total** | **4.70** | 3.45 | 3.05 |

## 5. Conclusion

Choose **A**: best durability, parallel safety, and downstream usability, with only two additive edits (ADR-002). B's only advantage is zero wiring, but it loses quality data on out-of-process resume and adds lifecycle overhead. C is more invasive.

## 6. Re-evaluation Triggers

- Review forbids edits to `agents/state.py` / `graph/setup.py` -> re-evaluate B;
- The subgraph architecture changes (whitelist removed or analysts become sequential) -> re-evaluate C/A;
- Envelope size becomes a checkpoint-performance problem -> consider "disk + state reference" hybrid.

## Stage 5 — Architecture Candidate Evaluation

### Decision problem

The existing Graph, Structured Helper, Factory, Router, CLI and Decision Log need testable classification, bounded recovery, technical fallback, audit and Baseline comparison while preserving Graph, State, rating and interface contracts. Drivers are visible runtime failure, consistent cross-stage semantics, traceable facts, bounded extra-call cost and offline verification within existing modules.

### Candidates

| ID | Approach | Summary |
|---|---|---|
| A (selected) | Shared Reliability Core + CLI side-path Audit + bounded Router recovery + read-only Baseline | Shared deterministic semantics/budget; actual call boundaries decide retry/fallback; CLI owns run outcomes; aggregator reads stored facts |
| B | Independent Agent/Stage-local error handling and statistics | Fewer shared-interface edits, but duplicated policy and inconsistent accounting |
| C | Graph-level middleware and event platform | Intercept execution and coordinate events/recovery; richer observation but invasive execution/state changes |

### Dimensions and weights

| Dimension | Weight | Focus |
|---|---:|---|
| Existing architecture/interface compatibility | 0.25 | Preserve order, State, public APIs and rating semantics |
| Runtime safety and consistent errors | 0.25 | Propagation, permitted fallback only and no fabricated outcomes |
| Audit/evidence completeness | 0.15 | Outcomes, usage coverage, actual switches and settlement provenance |
| Offline testability | 0.15 | Isolated timeout, parse, Router and Audit injections, including negatives |
| Complexity and extra-call cost | 0.15 | Bounded implementation, default retry cost and coordination risk |
| Extension cost | 0.05 | Evolving categories, observation points and bounded recovery |

Scores are design judgments from 1–5 (5 best), not experimental measurements. Weighted total is the sum of score times weight.

| Dimension | A | B | C |
|---|---|---|---|
| Compatibility | 5 (minimal boundary extensions) | 4 (distributed edits) | 2 (Graph wiring) |
| Safety/consistency | 5 (common categories, boundary decisions) | 2 (policy drift) | 4 (central interception, more execution semantics) |
| Audit completeness | 3 (run facts, no full call tree) | 2 (scattered formats) | 5 (event-level observation) |
| Testability | 5 (isolated classification/budget/audit/aggregation) | 3 (cross-caller assembly) | 3 (scheduler/event concurrency) |
| Complexity/cost | 5 (zero extra retries by default) | 2 (duplication and fragmented budgets) | 1 (platform maintenance) |
| Extension | 3 (incremental ports) | 3 (quick local edits, costly consistency) | 5 (richer platform) |
| Weighted total | 4.60 | 2.70 | 3.10 |

### Conclusion

Select A: deterministic shared categories, Structured eligibility and retry budgets address the main safety risks while preserving contracts. CLI audit and read-only aggregation allow fake-LLM, failure-injection and fixed-case verification without a new execution framework.

B is initially easy locally but risks divergent Timeout, Schema Parse, No Data and fallback semantics and fragmented budgets. C offers a richer call chain but changes Graph boundaries, adds persistence/concurrency work and exceeds the required run-level audit scope.

### Re-evaluation triggers

- Actual integration proves existing Helper/Router boundaries cannot preserve consistent exception/fallback semantics.
- Approved audit fields cannot express a critical failure/quality metric and tests demonstrate the lightweight design is insufficient.
- A new approved requirement needs whole-Graph deadlines, cross-process recovery or call-level event tracing.
- Material Graph scheduling, Agent interface or experiment-input changes invalidate current responsibilities and tests.

## Stage 2 — Architecture Candidate Evaluation

> Evaluates the Stage 2 architectural choice documented in ADR-004 against rejected alternatives.

### Decision problem

When `research_enabled=True`, Stage 2 must turn Stage 1 reports and `analyst_quality` into an auditable Bull/Bear debate and a Stage-3-compatible `investment_plan` without unbounded context growth, schema leakage across stages, or silent swallowing of provider runtime errors.

### Candidates

| ID | Approach | Summary |
|---|---|---|
| A | Prompt-only free-text debate | Pass raw debate history every turn; rely on prompt wording alone for quality and Manager format |
| **B (selected)** | Bounded deterministic structured cross-rounds + isolated Manager validator | Deterministic `shared_brief` + independent openings + `<=2` cross rounds with linked-excerpt summaries + private `EnhancedResearchPlan` (`research_support/manager_plan.py`) + 1 repair / programmatic Hold |
| C | Adaptive convergence + global semantic deduplication + crash-resumable execution | LLM-judged early stopping, cross-run embedding/LLM semantic deduplication, and idempotent external-call resume |

### Dimensions and weights

| Dimension | Weight | Focus |
|---|---:|---|
| Evidence & invariant protection | 0.30 | Deterministic quality filtering, lookahead masking, fact checks, and mandatory Manager dispositions |
| Cross-stage compatibility & fail-closed safety | 0.25 | Preserves Stage 1/3/5 contracts (`_ClaimsEnvelope`, public `investment_plan`, runtime error propagation) |
| Context & LLM call boundedness | 0.20 | Deterministic prompt compaction (no raw history replay) and hard per-turn/Manager call caps |
| Offline deterministic testability | 0.15 | Full offline verification without live network or non-deterministic judge loops |
| Implementation complexity | 0.10 | Code size, state footprint, and delivery risk within sprint scope |

Scores are design judgments from 1–5 (5 best).

| Dimension | A | B | C |
|---|---|---|---|
| Evidence & invariant protection | 1 | **5** | **5** |
| Cross-stage compatibility & fail-closed safety | 2 | **5** | 4 |
| Context & LLM call boundedness | 1 | **5** | 3 |
| Offline deterministic testability | 2 | **5** | 3 |
| Implementation complexity | **5** | 4 | 1 |
| **Weighted total** | **1.80** | **4.90** | **3.70** |

### Conclusion

Choose **B** (4.90, ADR-004): satisfies all critical evidence, boundary, compatibility, and call-budget invariants with 392 deterministic offline tests at `b6d1c6b`. Option A fails critical evidence and boundedness criteria; Option C introduces high complexity deferred explicitly to `docs/debt-register.md` (`DEBT-012`).

### Re-evaluation triggers

- Frozen baseline comparisons (`DEBT-011`) show fixed 2-round execution exceeds token or latency targets -> re-evaluate adaptive convergence early stopping (C).
- Stage 5 introduces crash-resumable `research_state` audit persistence and whole-run global deadlines -> reopen ADR-004 (`DEBT-012`, `DEBT-014`).
