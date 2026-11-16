# AGENTS.md — Coding Agent Entry Point (CS5351 Team Project)

> This file is the single entry point for the coding agent (opencode). At the start of every session, read this file, then follow the reading order in §2. Do not write code before reading the documents and receiving human approval.

## 1. Project and Build Target

- Project: TradingAgents (multi-agent financial analysis pipeline; `src/` layout).
- Course: CS5351 Agentic Software Engineering Project.
- Current scope: **Stage 3 Trader and risk integration** with the existing analyst, research, portfolio and audit modules.
- Mainline branch `master`; personal development branch `dev/zhuohongcun`. Pull requests into `master` require CI to pass.

## 2. Reading Order

1. `docs/req/requirements.yaml` + `docs/req/req-schema.json` — requirements registry and format constraints;
2. `docs/architecture/adr/` — architecture decisions (relevant: `002-analyst-guardrails.md`);
3. `architecture-blueprint.md` (repository root) — system boundaries and components (if it conflicts with code, code wins; never invent content);
4. `docs/architecture/invariants.md`, `runtime-policy-catalog.md`, `memory-design.md`, `trace-matrix.md`;
5. `docs/code-governance/structural-constraints.md`, `verification-constraints.md`;
6. `Prompt.md` — the launch instruction for this session.

## 3. Code Baseline and Environment

- Code baseline: the current `master` commit (at the time of writing: `70fdc92`). Where documentation and code disagree, **the code is authoritative**; report the discrepancy in the delivery note.
- Python: CI uses 3.13; local development uses conda environment **`tradingagents37`** (Python 3.13). Activate with `conda activate tradingagents37`; install with `python -m pip install -e ".[dev]"`.
- Offline tests run with `python -m pytest test/offline` (no API keys). `test/live/` requires real credentials and is not run by default.

## 4. Original Stage 1 Path Constraints

**Writable (the only allowed area for this stage)**

- `src/tradingagents/guardrails/**` (new package);
- `src/tradingagents/agents/analysts/**` (only the four analyst files and `turn.py`; existing exports must be preserved);
- `test/offline/test_guardrails_*.py` (new tests).

**Additive wiring only (must match ADR-002 exactly; do not expand)**

- `src/tradingagents/agents/state.py`: add the `analyst_quality` field and its private merge reducer;
- `src/tradingagents/graph/setup.py`: add the `"analyst_quality": dict` key to the `_analyst_graph()` output whitelist.

**Frozen (do not modify; if a change is required, stop and report to the supervisor)**

- `src/tradingagents/dataflows/**` (including `router.py`, `vendors/**`);
- `src/tradingagents/llm_clients/**`;
- `src/tradingagents/agents/tools.py` and `agents/structured.py`;
- `src/tradingagents/agents/researchers/**`, `agents/trader/**`, `agents/managers/**`, `agents/risk_mgmt/**`;
- `src/cli/**`, `src/main.py`, `default_config.py`, `pyproject.toml`;
- `.github/**`, `prompts/**` (prompt version files are maintained by humans), `docs/**` (human-maintained), `AGENTS.md`, `Prompt.md`;
- Any path not listed as writable above.

## 5. Original Stage 1 Module Organization

```
src/tradingagents/guardrails/
├── __init__.py      # Public API: render_quality_summary / get_quality / write_quality_summary /
│                    #             guard_analyst / record_prefetch / reset
├── config.py        # GUARDRAILS_* environment configuration (do not modify default_config.py)
├── ledger.py        # Tool-call trace parsing, outcome classification, thread-safe prefetch staging
├── envelope.py      # AnalystReportEnvelope (pydantic) + status verdict + to_dict()
├── evidence.py      # Snapshot/news evidence parsing + currency resolution
├── context.py       # compact_for_send(): send-time compaction (REQ-COST-001)
├── wrap.py          # guard_analyst(): terminal-round grading (does not catch inner exceptions; fail-closed)
├── checks/
│   ├── __init__.py  # run_checks(...) -> Finding[]
│   ├── degradation.py   # REQ-FR-002 .. REQ-FR-004 (D-1 classification lives in ledger.py)
│   └── currency.py      # REQ-FR-005
├── render.py        # render_quality_summary() / write_quality_summary()
└── policy.py        # severity -> disposition (annotate only in this version)
```

Import direction: `guardrails` may depend only on the standard library and `tradingagents.dataflows.*`. It must **not** import `graph/`, `agents/state.py`, or other agent modules. `turn.py` and the four analyst files may depend on `guardrails` (one-way; no cycles).

## 6. Integration Contracts (Must Not Break)

1. **Report text unchanged**: the contents of `state["market_report"]`, `state["sentiment_report"]`, `state["news_report"]`, `state["fundamentals_report"]` remain byte-identical.
2. **Exports preserved**: `market/news/fundamentals_analyst.TOOLS`, `turn.WRAP_UP`, `create_*_analyst(llm)`, and `take_turn(prompt, llm, tools, messages)` keep their names, types, and signatures.
3. **`analyst_quality`**: an optional state key whose value is `{analyst: envelope}` with keys `market / sentiment / news / fundamentals` (graph-config key `social` maps to `sentiment`). Parallel writes are merged by the state reducer.
4. **Downstream consumption**: `render_quality_summary(state)` returns either `""` or a summary block of at most 300 tokens. Downstream must not interpret an absent block as healthy.
5. **Fail-closed**: analyst runtime exceptions propagate unchanged; this layer does not produce degraded reports or absorb exceptions.
6. **Data-plane degradation**: router sentinel strings (`NO_DATA_AVAILABLE:` / `DATA_UNAVAILABLE:`) and sentiment placeholders (`<stocktwits unavailable:` / `<Reddit unavailable:`) are inputs to REQ-FR-001..003 and must not be swallowed or rewritten.

## 7. Verification Requirements (Every Round)

1. `ruff check --no-cache .` reports no errors (no-cache matches CI);
2. `python -m pytest test/offline` passes with **zero regression** against existing tests;
3. Each new requirement has tests in `test/offline/test_guardrails_*.py`, and the tests are **submitted and approved before implementation** (course Test Approval Gate);
4. Every requirement/invariant has a test mapping in `docs/architecture/trace-matrix.md`;
5. Prompt changes are semantic changes and must go through the semantic evaluation gate (human); they must not be mixed into a code commit.

## 8. Change and Commit Workflow

- Complete one small feature at a time; run verification; report files, test results, and deviations; **the supervisor (human) reviews and commits**. The coding agent must never run `git commit`, `git push`, force-push, or create a PR.
- Commit messages follow `feat|test|fix|docs|refactor: <scope> <summary>`. Do not add `Co-Authored-By` or any extra attribution trailer.
- Every AI-assisted change to `src/**`, `test/**`, `prompts/**`, requirements (`docs/req/**`), or architecture documents (`docs/architecture/**`) requires a matching update to `docs/ai-use-log.yaml`. Under the proposed `docs/code-governance/ai-use-provenance.md` policy, record the actual agent, model, session, changed paths, verification and human review. Represent unavailable metadata with its reason and digest-bound provenance. The session_kind field distinguishes workspace references from provider sessions. New or revised records must cover the committed batch.
- The supervisor commits to local `dev/zhuohongcun` and pushes to `origin/dev/zhuohongcun` after review.

## 9. Prohibitions

1. Do not modify frozen paths; if a change is unavoidable, stop and explain why (course rule: safety-path changes require an architecture decision and human approval).
2. Do not add third-party dependencies (pydantic and the rest are already declared).
3. Do not run tests against the network; do not write API keys, tokens, or credentials into code, logs, or the AI-use log.
4. Do not rewrite or delete existing tests to make new code pass.
5. Do not invent missing documentation; report documentation gaps to the supervisor.
6. Do not start writing code before an approved execution plan (see `Prompt.md`).

## Stage 3 integration scope

The Stage 1 writable and frozen lists above describe its original module work. Stage 3 extends the same baseline through the files listed in docs/stage03/governance/file-manifest.json. The module requirements also appear in the central requirement registry and trace matrix.

The active Stage 3 boundary is the existing research plan, guarded Trader proposal, ordered risk discussion and optional final vote. Stage 4 retains quantity calculation, account and price inputs, business review and optional local account application. The graph approval entry supplies saved Stage 3 configuration and requires the validated completed receipt.

Source owners review shared changes to graph, account, approval, audit and reliability code. The declared contribution does not grant blanket access to other files or establish a completed source-owner review. Preserve existing exports, checkpoints and upstream report text.
