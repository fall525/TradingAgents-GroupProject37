# TradingAgents — CS5351 Agentic Software Engineering Project

TradingAgents is a multi-agent financial-analysis application. Given a ticker and
a trade date, it produces a five-tier rating (Buy / Overweight / Hold /
Underweight / Sell) plus the analyst reports, research debate, trader proposal
and final portfolio decision that support the rating.

This repository is the CS5351 team project. It extends the upstream
TradingAgents baseline rather than replacing it. The current stage adds
**analyst-layer guardrails**: deterministic quality checks, a machine-readable
quality envelope, a downstream quality summary, and send-time context
compaction for the four upstream analysts (market / sentiment / news /
fundamentals).

## Architecture

The graph is a LangGraph workflow:

```
CLI / API entry
  └─ TradingAgentsGraph
       ├─ four analyst subgraphs (parallel)     ← Stage 1 guardrails
       ├─ Bull / Bear Researcher
       ├─ Research Manager
       ├─ Trader
       ├─ Risk debate (aggressive / conservative / neutral)
       └─ Portfolio Manager (final rating)
Data layer: dataflows (router + vendors)
Model layer: llm_clients
```

Each analyst subgraph produces its report plus an optional
`state["analyst_quality"]` envelope. The envelope carries the data-plane status,
deterministic findings, coverage and provenance; parallel writes are merged by a
state reducer. Downstream agents read `render_quality_summary(state)` when
assembling prompts. The guardrails layer never rewrites report text, never
absorbs analyst exceptions (fail-closed), and is fully inert when
`GUARDRAILS_ENABLED=false`.

Architecture decisions and constraints are in
[`docs/architecture/`](docs/architecture/). The coding-agent entry point and
allowed/frozen paths are in [`AGENTS.md`](AGENTS.md); the launch instruction is
[`Prompt.md`](Prompt.md).

## Repository organization

| Path | Contents |
|---|---|
| `src/tradingagents/` | Application package: agents, guardrails, graph, dataflows, LLM clients, memory, reporting |
| `src/cli/` | Command-line interface |
| `test/offline/` | Deterministic tests: no network, no API keys |
| `test/live/` | Tests that require real providers/credentials |
| `docs/req/` | `requirements.yaml` (machine-readable PRD) and `req-schema.json` |
| `docs/architecture/` | Blueprint, ADRs, invariant register, trace matrix, memory design, permission model, runtime policy catalog, evaluation artifacts |
| `docs/code-governance/` | Structural and verification constraints, MCP/tool manifest |
| `scripts/` | CI gate scripts (schema, test approval, semantic evaluation, AI-use log, permissions, exports) |
| `prompts/` | Versioned runtime prompts |
| `transcripts/` | Annotated coding-agent session transcripts (D5) |
| `.github/workflows/ci.yml` | Blocking-gate CI |
| `AGENTS.md`, `Prompt.md` | Coding-agent governance and launch prompt |
| `Report.md` | Team project report (D6) |

## Environment and setup

The team uses Python 3.13. Clone the repository and install in the repository
root.

### uv

```bash
uv venv --python 3.13
source .venv/bin/activate
uv pip install -e ".[dev]"
```

### Conda

```bash
conda create -n tradingagents37 python=3.13 -y
conda activate tradingagents37
python -m pip install -e ".[dev]"
```

### Verify

```bash
python -c "import tradingagents; print(tradingagents)"
tradingagents --help
```

On Windows, if the CLI subprocess hits a UTF-8/GBK encoding error, run
`set PYTHONUTF8=1` in CMD before retrying. Linux normally needs no such setting.

Provider API configuration follows the upstream project. See the upstream
README and `.env.example`; do not commit real credentials.

## Running the tests

```bash
# Offline suite (default; deterministic, no network or API keys)
python -m pytest test/offline

# Check live-test collection without calling providers
python -m pytest test/live --collect-only

# Full live suite (requires configured provider credentials)
python -m pytest test/live
```

`pytest` with no arguments collects only `test/offline/` (see
`pyproject.toml`). The offline suite covers the guardrails checks, renderer,
ledger, envelope, wrapper, disabled/fail-closed paths, compaction and a full
scripted graph run.

Known baseline exemption: three `test/offline/test_cache_writes.py::test_on_windows_*`
cases use `errno.EDEADLOCK`, which does not exist on macOS. They fail only on
macOS; Linux CI is unaffected. Tracked as DEBT-001 in
[`docs/debt-register.md`](docs/debt-register.md).

## CI blocking gates (D7)

CI runs on every pull request and push to `master`. A pull request cannot merge
unless all steps pass and branch protection requires the `checks` job.

| Gate | What it enforces |
|---|---|
| 1. Test approval | A `feat:` commit that adds guardrails/analyst code must be preceded by a `test:` commit adding guardrails tests (`scripts/check_test_approval.py`). |
| 2. Static analysis, contract, security/API surface, permissions | `ruff check .`, `pip check`, `compileall`, export-surface checks (`scripts/check_exports.py`), default-deny permission model and frozen-path/ADR checks (`scripts/check_permissions.py`). |
| 3. Schema | `docs/req/requirements.yaml` validates against `docs/req/req-schema.json`, with unique IDs and resolvable `depends_on` (`scripts/validate_requirements.py`). |
| 4. Semantic evaluation | A change to `prompts/` must also update `docs/architecture/evaluation-logbook.md` (`scripts/check_semantic_gate.py`). |
| 5. Regression | The full offline test suite must pass (`python -m pytest test/offline`). |
| 6. AI-use log | Code/test/prompt/requirements/architecture changes must update `docs/ai-use-log.yaml`; every entry must use the project's opencode agent, model and session (`scripts/check_ai_use_log.py`). |

Branch protection settings (required in the GitHub UI, not in the workflow
file): require the `checks` job, require at least one human approval, dismiss
stale approvals, and require review for safety-critical paths
(`graph/**`, `dataflows/**`, `llm_clients/**`, prompts, permissions).

## GitHub repository

The real project repository is
[fall525/TradingAgents-GroupProject37](https://github.com/fall525/TradingAgents-GroupProject37).

## Upstream

This project is based on
[TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents),
under its original license. This repository contains modifications developed
for the CS5351 Agentic Software Engineering Project.
