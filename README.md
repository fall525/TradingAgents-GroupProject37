# TradingAgents — CS5351 Agentic Software Engineering Project

TradingAgents is a multi-agent financial-analysis application. Given a ticker and
a trade date, it produces a five-tier rating (Buy / Overweight / Hold /
Underweight / Sell) plus the analyst reports, research debate, trader proposal
and final portfolio decision that support the rating.

This repository is the CS5351 team project. It extends the upstream
TradingAgents baseline rather than replacing it. The integrated source retains
the Stage 1 analyst guardrails, Stage 2 research workflow, Stage 4 portfolio
review and Stage 5 audit facilities. This contribution adds the **Stage 3
Trader and risk workflow**: guarded proposals, ordered risk discussion,
optional final voting and a validated handoff to portfolio review.

The analyst guardrails remain part of that pipeline: deterministic quality
checks, a machine-readable quality envelope, a downstream quality summary and
send-time context compaction for the four upstream analysts (market, sentiment,
news and fundamentals).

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
state reducer. The research agents use the shared
`render_quality_summary(state)` when assembling prompts. Stage 3 reads the
producer-owned envelopes through its own quality adapter and adds one local
summary to its filtered report views. The guardrails layer never rewrites
report text, never absorbs analyst exceptions (fail-closed), and is fully inert when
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

## Prompts and supervised-development evidence

The runtime instructions in the agent source files and the version records in
`prompts/` are part of the application and its reproducibility evidence.
`AGENTS.md`, `Prompt.md`, `.opencode/` and `.agent/` document the development
workflow, permissions and human approval gates. These files are intentional
artifacts for supervisor review.

The annotated sessions in `transcripts/` preserve genuine prompts, tool calls
and human interventions for D5. The supplied transcript covers Stage 1; it does
not establish Stage 3 session evidence. The Stage 3 technical report and author
details are in `docs/stage03/`. `Report.md` remains a team review draft while
member details, contribution weights and individual reflections are pending.

## Environment and setup

This delivery supports Python 3.14 with the recorded dependencies in
`requirements-py314.lock`. Run from the repository root. On Windows, create
and use a project virtual environment rather than the user-level Python packages.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-py314.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip check
```

If an environment already exists, verify its interpreter before reusing it.
For Linux or macOS, create it with `python3.14 -m venv .venv` and use
`.venv/bin/python` for the same install commands.

### DeepSeek configuration

Create the local configuration only when it does not already exist.

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.deepseek.example' -Destination '.env'
}
```

For Docker Compose, prepare this profile on the host. Compose passes the host
`.env` settings to the container. The DeepSeek example is excluded from the
Docker build context and is not copied into the image.

The DeepSeek template selects `deepseek` and `deepseek-flash` for both model
tiers. Enter a private key locally as `DEEPSEEK_API_KEY`, or set it for the
current PowerShell session without putting it in command history.

```powershell
$DeepSeekSecret = Read-Host 'DeepSeek API key' -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $DeepSeekSecret).Password
Remove-Variable DeepSeekSecret
```

Keep `.env` in the repository root and out of Git. Existing process variables
win over file values. An old provider or tier override can therefore select
OpenAI even when a DeepSeek key is present. The built-in defaults support other
providers, so the key and effective provider must agree.

### Verify and start

```powershell
.\.venv\Scripts\python.exe src/main.py doctor
.\.venv\Scripts\python.exe src/main.py --help
.\.venv\Scripts\python.exe src/main.py
```

Confirm that doctor lists `deepseek` and `deepseek-flash` for both tiers before
starting a DeepSeek analysis. If it lists a different provider, use the explicit
session settings in the startup procedure.

Doctor checks local configuration without sending requests. It does not verify
account validity, balance, model permissions or network access. For a deliberate
key-free check, use `doctor --offline` and the offline test suite.

The installed `tradingagents` command is equivalent when the environment is
active. Throughout the remaining commands, `python` means this project's
virtual-environment executable. Use its explicit path when the environment
has not been activated.

The full startup procedure, tier override settings and selected data-service
requirements are in
[Stage 3 startup](docs/stage03/Stage03_Startup_EN.md). Only the selected provider
needs its model-service key. FRED tools need their own key when used, and EDGAR
requests should use the operator's contact identity. Never commit real credentials.

### Optional incremental patch utility

`tools/apply_stage03.py` supports a separately prepared incremental package.
Pass an explicit `--package` directory containing `stage03.patch` and, when a
shared-configuration merge is needed, the desired
`repo_overlay/src/tradingagents/default_config.py`. `--repo` identifies the
root of a clean Git checkout. Without `--apply`, the command checks compatibility.

The full-source checkout is installed with the environment commands above.
Its repository root does not contain an incremental patch package for the
utility's default `--package` location.

## Running the tests

```bash
# Offline suite (default; deterministic, no network or API keys)
python -X utf8 -m pytest test/offline

# Check live-test collection without calling providers
python -X utf8 -m pytest test/live --collect-only

# Full live suite (requires configured provider credentials)
python -X utf8 -m pytest test/live
```

Use UTF-8 mode for these commands, especially on Windows installations whose
default text encoding is CP936/GBK. Some compatibility fixtures read UTF-8
source files with the process default encoding. The Linux CI environment
already uses UTF-8.

On Windows, set `TEMP` and `TMP` to a writable directory outside the user
profile before running the offline suite, for example `$env:SystemRoot\Temp`.
An existing cache-isolation assertion rejects paths beneath the user profile.
The Stage 3 startup guide includes the PowerShell setup.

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
| 4. Semantic evaluation | Prompt-version or embedded analyst-prompt changes require an evaluation-logbook entry, a prompt version bump and a recorded EVA PASS (`scripts/check_semantic_gate.py`). |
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
