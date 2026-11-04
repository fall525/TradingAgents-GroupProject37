# ADR-001: Initial Architecture (TradingAgents Pipeline)

| | |
|---|---|
| Status | Accepted (team baseline; code baseline `cc8963d`) |
| Decision owner | Team |
| Related requirements | All (see `docs/req/requirements.yaml`) |

## 1. Context

The course project builds on TauricResearch's TradingAgents multi-agent financial analysis framework. The team must extend the existing baseline rather than rewrite it, working in five stages (four analysts / research debate and manager / trader and risk / portfolio manager / baseline and audit).

## 2. Decision

Adopt the existing pipeline as the initial architecture:

```
Input (ticker, trade_date)
   -> four analysts (parallel subgraphs, each producing a report)
   -> Bull / Bear research debate -> Research Manager (investment_plan)
   -> Trader -> three-role risk debate -> Portfolio Manager (final_trade_decision / final_rating)
   -> persistence (decision log / report tree / audit)
```

- Analysts are **parallel subgraphs**: private message histories, with an `output_schema` whitelist controlling what is exported.
- Downstream stages communicate through the shared `AgentState`.
- All data access goes through `dataflows/router.py`; all model access goes through `llm_clients/`.
- Stage boundaries are documented in `AGENTS.md` and `docs/code-governance/structural-constraints.md`.

## 3. Alternatives

| Option | Description | Why not chosen |
|---|---|---|
| Rewrite as a single sequential graph | Remove subgraphs; run analysts in sequence | Breaks the existing parallel/export mechanism; too invasive |
| Introduce a unified event bus | All stages communicate via events | Beyond course scope; adds complexity with no driver |
| External orchestration service | Standalone service schedules stages | High deployment/operations cost; violates minimal invasiveness |

## 4. Consequences

- **Positive**: reuses a validated structure and test suite; stages can be developed in parallel.
- **Constraints**: parallel analyst subgraphs plus the whitelist mean cross-subgraph data must be wired explicitly (see ADR-002); downstream interface changes require cross-stage agreement.
- **Risks**: upstream refactors (e.g., changes to the subgraph mechanism) invalidate this ADR and require re-evaluation.

## 5. Reopen Conditions

1. The upstream baseline makes a breaking architectural change.
2. The course requires a multi-candidate architecture comparison and selects a different design.
3. Performance/cost evidence shows the parallel subgraphs are the bottleneck.
