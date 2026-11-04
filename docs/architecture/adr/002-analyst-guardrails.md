# ADR-002: Wiring Analyst Quality Data (Additive State Key + Subgraph Export Whitelist)

| | |
|---|---|
| Status | Accepted (2026-11-04) |
| Decision owner | Stage 1 (analyst layer) + Stage 2/3 merge review |
| Related requirements | REQ-FR-006, REQ-INV-005, REQ-INV-006, ARCH-EA-001 |
| Code baseline | `master` @ `cc8963d` |

## 1. Context

The four upstream analysts (market / sentiment / news / fundamentals) are implemented as **parallel subgraphs**:

- Each analyst subgraph is built by `graph/setup.py::_analyst_graph()` using `StateGraph(AgentState, output_schema=...)`.
- `output_schema` is an **export whitelist**: only listed keys bubble from a subgraph back to the parent graph. This is what keeps the parallel analysts from contaminating each other's message channels.
- The four subgraphs write to the parent state in parallel; a channel shared by them needs a **merge reducer** to avoid lost updates.

This layer must deliver each analyst's quality envelope (status / findings / provenance / coverage, etc.) to downstream consumers (Bull/Bear, Trader, PM) and to audit/Baseline. Downstream reads it either structurally from `state["analyst_quality"]` or by calling `render_quality_summary(state)` for prompt injection.

## 2. Alternatives

| Option | Approach | Pros | Cons |
|---|---|---|---|
| **A (chosen)** | Add an `analyst_quality` field to `AgentState` (with a merge reducer); add one key to each subgraph's `output_schema` | Persists with the checkpoint; consistent with "state is the channel"; simple for downstream | Touches two shared files (both purely additive) |
| B | In-process registry keyed by ticker+date; no state change | Zero wiring changes | Lost on out-of-process resume; extra lifecycle/thread-safety; not checkpointed |
| C | Wrap a node in the parent graph, invoke the subgraph manually, read its full return value | No whitelist change | More graph-layer changes; breaks subgraph encapsulation; complex with the parallel barrier |

## 3. Decision

Adopt **Option A**, with exactly two **purely additive** edits (no deletions, renames, or signature changes to existing keys):

1. `src/tradingagents/agents/state.py`
   - Add a private merge function:
     ```python
     def _merge_analyst_quality(left: dict | None, right: dict | None) -> dict:
         return {**(left or {}), **(right or {})}
     ```
   - Add to `AgentState`:
     ```python
     analyst_quality: Annotated[dict, _merge_analyst_quality]
     ```
2. `src/tradingagents/graph/setup.py` (inside `_analyst_graph()`)
   ```python
   output = TypedDict(
       f"{spec.key.capitalize()}Report",
       {spec.report_key: str, "analyst_quality": dict},
   )
   ```

Analyst nodes return `{"analyst_quality": {analyst: envelope}}` on the terminal round; parallel branches merge through the reducer; downstream reads it read-only.

## 4. Rationale

- The whitelist mechanism prevents the parent graph from reading subgraph-internal state directly; Option A is the smallest change that connects quality data to the existing channel.
- The reducer is required for parallel writes to the same channel (otherwise keys are lost or the write conflicts).
- Option B's zero-wiring advantage is offset by losing checkpoint persistence; Option C is more invasive.

## 5. Consequences

- **Positive**: downstream (Stage 2/3/4) reads quality through a single key; audit/Baseline can observe it in the same state; quality data survives checkpoints.
- **Constraints**: the `analyst_quality` field definition, reducer, and whitelist key are **owned solely by Stage 1**. Other members adding their own state fields (e.g., `research_state`, `stage3_*`) must not redefine this channel.
- **Merge note**: `agents/state.py` and `graph/setup.py` are also modified by Stage 2/3 for their own fields; both sides' additions must be preserved.
- **Data contract**: keys are `market / sentiment / news / fundamentals` (graph-config `social` maps to `sentiment`); downstream treats missing data as `unknown`, never as healthy.

## 6. Reopen Conditions

1. Review forbids edits to `agents/state.py` or `graph/setup.py` (fall back to Option B).
2. The subgraph architecture changes (e.g., the `output_schema` mechanism is removed or analysts become sequential).
3. Envelope size becomes a checkpoint-performance problem (store on disk and keep only a reference).
4. Quality data must survive across runs for Baseline comparison (extend persistence/versioning).
