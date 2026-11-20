# Memory and State Design — Analyst Layer (Stage 1)

> Answers: what state survives sessions, interruptions, and versions; write/read policy; ownership; retention; privacy.

## 1. State Channel: `state["analyst_quality"]`

- **Type**: `dict[str, dict]` — `{analyst: envelope}`.
- **Owner**: Stage 1 (analyst layer) is the only writer; downstream is read-only.
- **Write timing**: on each analyst subgraph's terminal round (`AIMessage.tool_calls` empty, including wrap-up rounds), the wrapper writes `{analyst: envelope}`.
- **Parallel semantics**: four subgraphs write concurrently; the channel declares a merge reducer `{**left, **right}` in `agents/state.py`, combining by analyst key without lost updates.
- **Subgraph export**: the `_analyst_graph()` `output_schema` whitelist in `graph/setup.py` includes `analyst_quality`; without it the subgraph's write would not reach the parent.
- **Read**: downstream uses `state.get("analyst_quality")` (missing = `unknown`) or `render_quality_summary(state)`; it must not mutate the dict.
- **Versioning**: the envelope carries `schema_version: "1.0"`; field changes bump the version and are recorded here and in the ADR.
- **Serialization**: values are plain `model_dump()` dicts (JSON-serializable) and persist with the LangGraph checkpoint.

## 2. Persisted Artifacts: `quality/*.json`

- **Path**: `{results_dir}/{ticker}/quality/{analyst}.quality.json` (ticker path-sanitized; `GUARDRAILS_PERSIST_DIR` may override the root).
- **Timing**: written when an analyst finishes grading; best-effort (failures are swallowed and never affect the main flow).
- **Content**: the full envelope (including the `report_md` copy, `findings`, `provenance`, `metrics`).
- **Purpose**: audit, review, demonstration, and an optional future Baseline data source.
- **Retention**: follows the operational policy of `results_dir` (kept by default; cleanup is decided by the user/CI).

## 3. Run-Scoped Staging (not in state)

- `guardrails/ledger.py` stages sentiment prefetch records in thread-local storage keyed by analyst for the wrapper to read on the terminal round; each analyst subgraph runs on its own worker thread, so parallel analysts never see each other's staging. `reset()` clears the current thread's store for tests.
- Tool traces are not separately stored in state: the wrapper parses the subgraph's private message history (`AIMessage.tool_calls` paired with `ToolMessage` by `tool_call_id`).
- Rationale: tool traces belong to the subgraph's private history; keeping them out of the parent state avoids polluting it and inflating checkpoints.

## 4. Interruption and Resume

- `analyst_quality` persists with checkpoints: an in-process resume keeps it; an out-of-process resume from an older checkpoint that lacks the key is treated as `unknown` by downstream.
- If the run stops before an analyst completes, that analyst's key is absent and is treated as `unknown`; no default `ok` is used to fill it.

## 5. Ownership and Write Permissions

| Resource | Writer | Reader |
|---|---|---|
| `state["analyst_quality"]` | Stage 1 wrapper | Bull/Bear, Trader, PM, audit (read-only) |
| `quality/*.json` | Stage 1 wrapper | Human audit, future Baseline (read-only) |
| `ledger` internal staging | Stage 1 (analyst node / wrapper) | Stage 1 wrapper |

## 6. Privacy and Security

- No API keys, tokens, or credentials are written; `report_md` contains only analyst report text.
- `provenance` stores only tool name, arguments (dates, etc.), outcome, and the configured vendor chain; it does not store full vendor responses.
- Error information stores only the exception type and a safe summary, never the full exception object.

## 7. Retention and Versions

- Schema version: `1.0`; breaking changes bump the version and record the migration strategy in the ADR.
- Backward compatibility with old checkpoints: all reads are `.get()`-defensive; absence means `unknown`.

## Stage 4 bounded review memory

Stage 4 keeps its DecisionRecord and ReviewRecord outside the LangGraph state channel. `RecordStore` persists
the complete numerical decision basis and uses the repository file-lock helper plus temporary-file replacement.
The record key is stable across replays. A different payload for an existing decision or review key is rejected.

`evaluate_review()` uses one fixed future boundary and the same initial snapshot for Actual, Reference and HOLD.
Missing observations remain `PENDING`; invalid identity, dates or quantities become `REJECTED`; only a complete
calculation becomes `ACCEPTED`. `AcceptedMemoryStore` admits an accepted review once per decision and evaluation
window. `suggest_reduction()` filters by both decision and evaluation dates and can only reduce the current
same-direction candidate within its existing hard limit. No future observation is written into the original
decision, and no memory suggestion can authorize execution.
