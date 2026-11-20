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

## Stage 5 — Run State and Persistence

Stage 5 separates run-time recovery control, CLI audit and investment records. The budget lives for one run; independent files store run facts; aggregation reads existing evidence without owning Graph state or investment decisions.

### Run-scoped RecoveryBudget and Audit Scope

- **Type/owner**: `src/tradingagents/reliability.py` provides RecoveryBudget and fallback-recording Scopes. CLI creates/binds them at run start; Router requests retry permission and records actual Vendor switches.
- **Lifetime**: Each CLI run has an independent budget. Concurrent idempotent reads within that run share it. Scope exit restores the previous context; later runs do not inherit consumed attempts.
- **Writes**: `request_retry()` consumes one extra attempt only for eligible classified idempotent reads. `snapshot()` observes used/remaining allowance. Default `app_retry_max_attempts=0` adds no application call.
- **Reads**: Router reads the current budget; CLI reads safe counts/reasons. Ordinary Agents do not mutate it. The Python API without a bound CLI Scope creates no extra application retries or CLI Audit.
- **Concurrency**: Allocation and snapshots are synchronized to prevent run-wide overruns and cross-run counter leakage.
- **Boundary**: Budgets, recorders and collectors do not enter AgentState or its merge protocol.

### Persistent artifacts and ownership

| Resource | Writer | Reader | Contents/timing |
|---|---|---|---|
| `<run_dir>/audit/run_audit.json` | CLI AuditSession | CLI, reviewers, aggregator | Running at start; terminal status, audit completeness, whitelisted configuration, observed usage and safe failures at finish |
| `<run_dir>/audit/run_audit.md` | CLI AuditSession | Reviewers | Rendered from the same terminal JSON object; no independent metric calculation |
| Usage/retry/fallback snapshots | StatsCallbackHandler and reliability | AuditSession | Observed calls/tokens/coverage, permitted additional attempts and actual technical switches |
| Native Decision Log | Existing project decision workflow | Existing workflow; aggregator read-only | Investment rating and native settlement status; Stage 5 does not replace decision ownership |
| Manifest / Cases CSV / Summary MD | Offline aggregator | Reviewers/comparison | Generated from fixed-case Audit and Decision Log inputs without overwriting them |
| Original Derived Settlement Sidecar | Separate offline settlement step | Normalization adapter read-only | Derived returns/Alpha from historical prices; native Pending remains unchanged |

Run IDs distinguish execution. Constrained relative artifact references prevent unrelated outputs from appearing to belong to a case. Baseline and Candidate use independent logs and matching case_id values, preventing settlement contamination.

### Interruption and completion

- Valid final five-tier ratings produce success; explicit REVIEW produces review_required; runtime exceptions or invalid/missing decisions produce failed; caught external interruption produces interrupted.
- Business status and audit_status are independent. Audit write failure cannot alter the rating, return or original exception.
- JSON uses a same-directory temporary file and `os.replace()`. Markdown uses the same terminal facts. They are not a cross-file transaction, and Markdown existence does not establish a terminal JSON outcome.
- Forced termination can leave running JSON. Do not automatically relabel it failed/interrupted. Stage 5 adds no checkpoint-recovery or cross-run resume service; a restarted process does not restore the old RecoveryBudget.

### Versions, retention and privacy

- Audit has an explicit Schema Version; Manifest records identities, code provenance and actual configuration. Changed schemas/denominators require updated read/compare contracts.
- Unknown tokens, SDK HTTP attempts and SDK retry counts remain unavailable. Pending has no Alpha; Hold does not enter directional hit rate.
- Existing run/results-directory management controls retention. Stage 5 adds no background cleanup, external audit service or cross-process recovery.
- Persist only allowed Provider/model identifiers, safe configuration, calls/tokens, redacted failure categories, fallback provenance and safe artifact references. Exclude complete Prompts, Responses, AgentState, API keys, authentication headers, raw exceptions and sensitive tool parameters.

Related: `REQ-FR-022`–`REQ-FR-027`, `REQ-FR-030`, `REQ-INV-023`–`REQ-INV-025`, `ARCH-EA-003`; INV-S5-2/3/4. The published Original experiment uses an explicitly extended normalized Manifest and separate settlement adapter, not a successful native strict-Manifest aggregation.
