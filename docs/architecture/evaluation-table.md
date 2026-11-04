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
