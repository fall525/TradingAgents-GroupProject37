# Architecture Blueprint

> This is the master constraint document for the system, read by the Plan agent and the team. The current revision focuses on Stage 1 (analyst-layer guardrails); other stages append their sections under the same structure. Do not invent undocumented content. Where this document and the code disagree, the code is authoritative and the discrepancy must be recorded in review.

## 1. Scope and Goals

- System: TradingAgents, a multi-agent financial analysis pipeline. Input `(ticker, trade_date)`; output a five-tier rating (Buy / Overweight / Hold / Underweight / Sell) plus the underlying reports.
- Course goal: deliver a verifiable, maintainable, auditable AI-enabled application with an AI coding agent under human supervision. This stage delivers the **analyst-layer guardrails**: deterministic quality checks, a quality contract, and context/cost governance.
- Non-goals: changing trading-decision logic; modifying downstream agent reasoning; online training or automated trading.

## 2. Architectural Drivers

1. **Verifiable**: program rules (not an LLM) produce machine-readable quality verdicts.
2. **Auditable**: every run is traceable (ledger, envelope, persisted files).
3. **Minimally invasive**: report text, graph topology, and exported interfaces stay unchanged.
4. **Cost-aware**: send-time context compaction reduces repeated tokens.
5. **Failure isolation**: data-plane degradation is made explicit; runtime exceptions are fail-closed and never disguised as success.

## 3. System Boundaries and Components

```
CLI / API entry
   └─ TradingAgentsGraph (orchestration)
        ├─ four analyst subgraphs (parallel)      <- Stage 1 quality-check point
        │    ├─ Market / Sentiment / News / Fundamentals
        │    └─ Guardrails side path: ledger -> checks -> Envelope -> state + disk
        ├─ Bull / Bear Researcher                 <- Stage 2
        ├─ Research Manager                       <- Stage 2
        ├─ Trader                                 <- Stage 3
        ├─ Risk debate (3 roles)                  <- Stage 3
        └─ Portfolio Manager                      <- Stage 4 (final decision)
Data layer: dataflows (router + vendors)          <- frozen for this stage
Model layer: llm_clients                          <- frozen; timeout implemented by Stage 5
Observability: CLI audit / Baseline               <- Stage 5
```

- Analyst layer: four reports + the optional `state["analyst_quality"]` key + `quality/*.json` artifacts.
- Downstream: Bull/Bear, Trader, and PM call `render_quality_summary(state)` when assembling their prompts (one line each, owned by each stage).
- Audit/Baseline: Stage 5; this stage does not modify its code.

## 4. Authority Boundaries (Advisory vs Authoritative)

- **Authoritative**: program-computed quality verdicts (status / findings / coverage / provenance), the deterministic verified snapshot, and ledger classification.
- **Advisory**: LLM report text itself; how downstream uses the quality verdicts is governed by each stage's prompt rules (a soft constraint).
- **Non-fabrication**: missing data must never be filled with defaults; exceptions must never be rewritten as normal results.

## 5. Coding-Agent Workflow

1. Read `AGENTS.md` and `Prompt.md`.
2. Produce an execution plan (traceability / interface / scope / testing / steps) and **stop for human approval**.
3. Tests first -> human approves tests -> implement -> verify (`ruff` + `pytest`) -> human review -> supervisor commits.
4. Each step is independently verifiable; the agent never runs unattended to completion.

## 6. Permissions and Governance

- File-level read/write rights are defined in `.opencode/permissions.jsonc` and `AGENTS.md` §4; the default is deny.
- Safety-path changes require an ADR, owner review, and human approval.
- `docs/ai-use-log.yaml` must be updated for AI-assisted code/prompt changes.

## 7. Verification Strategy

- Structural: `ruff check --no-cache .` and module-boundary review.
- Regression: `python -m pytest test/offline` with zero regression.
- Behavioural: `test/offline/test_guardrails_*.py` with seeded-fault positive cases and clean negative cases.
- Semantic: prompt changes go through the human semantic evaluation gate.
- CI: `.github/workflows/ci.yml` implements the six D7 blocking gates (test approval, static/contract/permission, requirements schema, semantic evaluation, regression, AI-use log) on pushes/PRs to `master`.

## 8. Observability

- Runtime: `state["analyst_quality"]` (in memory, checkpointed) and `quality/*.json` (on disk).
- Cost: `envelope.metrics` (best-effort); global token stats via the existing callback (Stage 5).
- Audit: Stage 5's `run_audit.json/.md`; this stage's data-plane degradations are outside its first-version coverage by team decision.

## 9. Change Policy

- Small, single-purpose commits, traceable to requirements.
- Changes that break the export surface or report text require an ADR and human approval.
- If docs and code disagree, code wins; record the discrepancy and fix the docs in the same sprint.
- Any cross-stage interface change must be agreed by both sides and reflected in both documents.
