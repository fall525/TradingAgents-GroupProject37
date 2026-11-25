# TradingAgents — CS5351 Agentic Software Engineering Project

TradingAgents is a multi-agent financial-analysis application. Given a ticker and
a trade date, it produces a five-tier rating (Buy / Overweight / Hold /
Underweight / Sell) plus the analyst reports, research debate, trader proposal
and final portfolio decision that support the rating.

This repository is the CS5351 Group 37 team project. It extends the upstream
TradingAgents baseline across five integrated stages. **S1** checks analyst
evidence so **S2** can use its quality information when building and validating
the research plan. **S3** turns that plan into a trade proposal and checks the
risk discussion before handing the result to **S4**, which controls approval and
simulated account changes. **S5** sets the rules for technical recovery and
records what happened across the workflow.

The analyst guardrails remain part of that pipeline: deterministic quality
checks, a machine-readable quality envelope, a downstream quality summary and
send-time context compaction for the four upstream analysts (market, sentiment,
news and fundamentals).

## Architecture

The LangGraph workflow and its approval and audit boundaries:

```
CLI / API entry
  └─ TradingAgentsGraph
       ├─ S1: Four parallel analysts → reports and evidence quality
       ├─ S2: Bull / Bear debate → Research Manager → investment plan
       ├─ S3: Trader → risk discussion / optional vote → validated handoff
       └─ S4: Portfolio Manager → final rating
S4 approval: validated handoff → sizing and limits → review when required
             → optional application to a simulated account
S5 across the workflow: failure classification and bounded recovery
                        CLI run audit → stored evidence for offline comparison
Data layer: dataflows (router + vendors)
Model layer: llm_clients
```

**S1 — Analyst evidence.** Each parallel analyst produces a report and, when
guardrails are enabled, an optional `state["analyst_quality"]` envelope with
data status, findings, coverage, and provenance. A state reducer merges parallel
quality writes, and `render_quality_summary(state)` provides a downstream
summary. The guardrails preserve report text and propagate analyst exceptions.
Set `GUARDRAILS_ENABLED=false` to disable them.

**S2 — Bounded research.** With `research_enabled=True`, Bull and Bear use
admitted excerpts and bounded discussion rounds. The Research Manager checks
evidence references and consistency before passing the public `investment_plan`
to S3. The original research path remains available through the configuration.

**S3 — Proposal and risk handoff.** The Trader reads the plan and a filtered view
of the analyst reports. The risk discussion checks speaker order and turn
limits, with voting available as an option. The handoff receipt records the
proposed direction, evidence quality, and any reasons for portfolio review.

**S4 — Portfolio decision and approval.** The Portfolio Manager produces the
rating. A separate deterministic approval step checks the handoff against the
account snapshot, quote, sizing rules, and portfolio limits. Resolve any required
human review before applying the approved action. Local application is optional
and requires a supplied simulated account.

**S5 — Reliability and audit.** Shared policies classify runtime failures and
bound retries and technical fallbacks. On CLI runs, the audit records the
outcome and the recovery actions that actually occurred. Offline baseline
comparison reads stored run evidence for matching cases.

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

The annotated sessions in `transcripts/` document coding-agent work and human
interventions for D5. The [team report](Report.md) describes the five stages,
their integration and evaluation, and the members' contributions and
reflections.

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

# Live suite (requires configured provider credentials)
python -X utf8 -m pytest test/live

# Full suite (offline + live; requires configured provider credentials)
python -X utf8 -m pytest test/offline test/live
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

The [CI workflow](.github/workflows/ci.yml) runs its `checks` job on pull
requests targeting `master` and on pushes to `master`.

| Gate | What it enforces |
|---|---|
| 1. Test approval | Human reviewers approve tests before implementation. The automated check covers test-commit ordering for the guardrails and analyst paths listed in `scripts/check_test_approval.py`. |
| 2. Static analysis, contracts, API surface and permissions | `ruff check .`, `pip check`, `compileall`, export-surface checks (`scripts/check_exports.py`), and permission and frozen-path/ADR checks (`scripts/check_permissions.py`). |
| 3. Schema | `docs/req/requirements.yaml` validates against `docs/req/req-schema.json`, with unique IDs and resolvable `depends_on` (`scripts/validate_requirements.py`). |
| 4. Semantic evaluation | For detected runtime-prompt changes, the checker validates the prompt version bump and recorded EVA PASS in the evaluation logbook (`scripts/check_semantic_gate.py`). Fixed-set evaluation and human review are required for prompt or model changes. |
| 5. Regression | The full offline test suite must pass (`python -m pytest test/offline`). |
| 6. AI-use log | Code/test/prompt/requirements/architecture changes must update `docs/ai-use-log.yaml`; every entry must use the project's opencode agent, model and session (`scripts/check_ai_use_log.py`). |

GitHub branch protection is currently unavailable for this repository's
configuration. In merge review, the team must verify the `checks` result and
human approval. Safety-critical changes require a corresponding ADR and
human review.

## GitHub repository

The real project repository is
[fall525/TradingAgents-GroupProject37](https://github.com/fall525/TradingAgents-GroupProject37).

## Upstream

This project is based on
[TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents),
under its original license. This repository contains modifications developed
for the CS5351 Agentic Software Engineering Project.
