# ADR-006 — Stage 5 Reliability, Run Audit and Baseline

| Field | Decision |
|---|---|
| Status | Implemented architectural decisions, documented retrospectively; this integration does not create historical approval |
| Responsibility | Stage 5 in coordination with shared-interface and caller owners |
| Related scope | FR-001, FR-002, FR-003, AUD-001, BAS-001; Stage 5 central requirements and Trace Matrix |
| Components | `src/tradingagents/reliability.py`, `agents/structured.py`, `llm_clients/factory.py`, `dataflows/router.py`, `src/cli/audit.py`, `src/cli/run.py`, `src/tradingagents/baseline.py` |

## 1. Context

TradingAgents already provides a multi-Agent Graph, Structured Helper, LLM Factory, Data Router, CLI, callback statistics and Decision Log. Failure handling and evaluation evidence are distributed. Structured-output compatibility failures can be confused with model-runtime failures; Router recovery needs a run-wide application budget; CLI needs machine-readable run facts; fixed cases need reproducible aggregation and comparison.

Stage 5 preserves Graph order, AgentState, Prompts, decision fields and interfaces while adding:

1. Reliability (FR-001/002/003): common error semantics, per-request timeout, bounded idempotent-read retries and explicit technical switches.
2. Audit (AUD-001): real CLI outcomes, observable usage, technical failures and artifacts, isolated from business execution.
3. Baseline (BAS-001): fixed cases/configuration, offline execution/settlement metrics, and exact case_id pairing.

Drivers are reliability, auditability, safety, reproducibility and integration cost. Runtime failure cannot be disguised as a decision. Unknown observations cannot become zero. Observation and recovery cannot take control of the Graph.

## 2. Architectural design process

### 2.1 Drivers and decomposition

| Responsibility | Component | Excluded responsibility |
|---|---|---|
| Classification and safe summaries | `reliability.py` | Requests, self-initiated retries or investment decisions |
| Structured compatibility | Shared Helper and actual caller | Treating runtime timeout/auth/rate/network failures as text output |
| Request timeout | Factory | A hard whole-Graph deadline |
| Application retry budget | RecoveryBudget + Router | Automatically retrying all LLM calls or side effects |
| Technical-switch records | record_fallback at the actual boundary | Counting Hold/REVIEW as fallback |
| CLI audit | AuditSession + run boundary | AgentState changes or altered business returns/exceptions |
| Baseline aggregation/comparison | `baseline.py` | Graph execution, external prices, reruns or settlement generation |

The process identifies drivers and fixed boundaries, decomposes responsibilities, compares tactics, defines interfaces/data ownership, and verifies negative cases and actual runs. Reliability is the shared lower layer; audit and aggregation consume facts without becoming Graph dependencies.

### 2.2 Alternatives and trade-offs

| Decision | Selected A | Alternatives | Trade-off |
|---|---|---|---|
| Error and Structured boundary | Shared deterministic classification + call-boundary policy | B: each Agent catches locally; C: generic Graph middleware | Consistent semantics without Graph takeover; callers must wire actual switches |
| Timeout and Router recovery | Factory timeout + shared RecoveryBudget + configured Vendor chain | B: automatic retry everywhere; C: global Deadline/scheduler/circuit breaker | Bounded extra cost using existing interfaces; no hard Graph deadline |
| Audit and Baseline | CLI side-path AuditSession + offline read-only aggregation | B: distributed Agent logging; C: AgentState event bus; D: combined online execution/settlement/rerun platform | Independent observation/evaluation; requires real execution and settlement inputs |

## 3. Decision

Select A in all three groups, extending existing deterministic boundaries.

### 3.1 Error classification and Structured boundaries

`ErrorCategory`, `FailureInfo` and `classify_error()` provide TIMEOUT, RATE_LIMIT, AUTHENTICATION, INVALID_INPUT, NO_DATA, STRUCTURED_UNSUPPORTED, PROVIDER_UNAVAILABLE, SCHEMA_PARSE, PERSISTENCE, SECURITY and UNKNOWN. Safe summaries contain category, component, operation, recovery eligibility and a redacted message, not raw Prompts, Responses, authentication data or exception objects. UNKNOWN is non-recoverable by default.

Explicitly unsupported Structured, None and definite Schema/parse failures may use free-text compatibility. Timeout, rate-limit, authentication, network, Provider-runtime and unknown failures propagate. Free-text failure also propagates; it does not generate BUY, SELL or Hold.

`record_fallback()` records actual technical switches only. A caller does not duplicate a Helper record. PM-owned free-text branches record once before their local call. Hold and REVIEW are business outcomes.

### 3.2 Single-request timeout and bounded data recovery

Factory forwards the default `llm_timeout_seconds=180` to supported clients. This controls a request, not the whole Graph. `llm_max_retries` remains SDK policy; `app_retry_max_attempts=0` means no additional application calls by default. Unobservable SDK HTTP attempts remain unknown.

RecoveryBudget grants run-scoped extra requests only for classified retryable idempotent reads. It does not add application retries to ordinary Agent LLM calls. Exhausted budgets and authentication, invalid-input, security or unknown failures do not permit more calls.

Router follows the configured Vendor order and records a fallback only when switching to another configured Vendor. Exhaustion preserves existing unavailable semantics instead of constructing data, reports or ratings.

### 3.3 CLI audit and read-only Baseline

CLI owns AuditSession start, finish and exception boundaries. Outcomes are success, review_required, failed and interrupted; audit_status is independent. Running JSON is atomically written at start, terminal JSON replaces it at finish, and Markdown is rendered from that final object.

The whitelist covers run identity, safe configuration, start/end time, duration, observable calls/tokens/coverage, final rating, categories, actual switches and existing artifacts. Unknown usage/SDK attempts are not zero. Complete Prompts, Responses, secrets and raw exceptions are excluded. Observer failure preserves the business return and original exception.

`aggregate_baseline()` reads Manifest, Audit JSON and Decision Log and creates three outputs. `compare_baselines()` pairs matching case_id values only. Neither invokes the Graph, models, market prices, reruns or settlement.

The six cases are AAPL/GOOGL/AMZN on 2024-03-15 and 2024-09-16, with four analysts, recorded research/risk rounds, five trading days and SPY. Per-case identities and logs remain independent. Metrics preserve terminal outcomes, Duration P50, settlement and directional/Alpha denominators. Pending is not settled zero return; Hold is not directional and REVIEW is unscored.

## 4. Rationale

Shared semantics avoid inconsistent Stage-local classifications without taking over execution. The actual request boundary decides whether to continue, allowing isolated fake-LLM tests of compatibility and propagation.

Bounded explicit recovery distinguishes SDK retry, application retry, request timeout and Graph deadline. Factory/Router are existing boundaries that permit predictable extra cost without a new orchestration platform.

CLI knows the run lifecycle, so side-path audit can observe facts without Graph awareness. Read-only aggregation prevents reruns from concealing failures and distinguishes execution success from investment-quality success.

## 5. Consequences

- Positive: common categories/recovery eligibility, zero extra application retries by default, deterministic terminal-audit tests, and retained failures/missing metrics.
- Structural: preserve Graph order, State, Prompts, decision fields and signatures; keep Audit/RecoveryBudget out of State/Checkpoint and reliability independent of CLI.
- Operational: timeout support varies by client; unobserved SDK attempts cannot be inferred; fallback requires a real switch.
- Integration: S1/S3 use shared Helpers; S2 Hold is not technical fallback; S4 local switching requires its own recorder wiring and node-level tests.
- Experiment: frozen Original + Passive Audit has 6/6 success, 119 logical calls and 1,487,303 tokens. Derived settlement gives 4/6 directional coverage, 2/4 hits and approximately +1.64% Mean Alpha. Native logs remain Pending and derived Resolved facts remain separate. BAS-001.normalized.1 is incompatible with the native strict Manifest reader; Candidate is unexecuted.
- Verification: M1/M2/Baseline, CLI, Vendor Router and full-Graph offline tests cover the implemented core. PM evidence must exercise the real PM branch and Audit Scope. Archived review verdicts do not establish a new human approval.

## 6. Reopen conditions

1. A reproducible failure class or approved switch cannot be expressed by current contracts.
2. A new approved requirement needs a whole-Graph hard deadline, non-idempotent recovery or call-level audit, and tests show the lightweight design is insufficient.
3. Real integration exposes a shared Helper/Factory/Router/CLI conflict with approved callers.
4. Case definitions, metric denominators, settlement or ownership materially change comparability.

## 7. Permission-artifact integration

The course JSONC artifact retains default deny and the complete Stage 1 text and rule order, including guardrails/analyst grants and ADR-002 additive wiring limits. A marked Stage 5 (S5) section is appended after the legacy catch-all. Its compatibility overlay restates the original read-only baseline and five specific Stage 1 grants before the task-scoped Stage 5 ask rules and final protections. With intended last-match evaluation, this is equivalent to the reviewed effective policy for every path; it removes no Stage 1 rule and changes no Stage 1 grant value. This documents intended governance; the artifact is not evidence of native OpenCode or OS enforcement. A local evaluator checks representative effective rules. Human review remains required for permission-policy changes. This documentation PR grants no runtime implementation task and does not alter CI checkers.
