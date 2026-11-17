# CS5351 Agentic Software Engineering Project — Team Report

> Technical review draft. This report documents the Stage 1 analyst guardrails
> and shared governance evidence. Team membership details, agreed contribution
> weights and individual reflections remain incomplete. The Stage 3 technical
> report and confirmed author details are in `docs/stage03/`.

## 1. Project overview

TradingAgents is a multi-agent financial-analysis application. Given a ticker
and a trade date, it produces a five-tier rating (Buy / Overweight / Hold /
Underweight / Sell) and the analyst reports, research debate, trader proposal and
portfolio decision that support the rating. The application is built as a
LangGraph workflow: four upstream analysts run in parallel, followed by
Bull/Bear researchers, a Research Manager, a Trader, a three-role risk debate
and a Portfolio Manager.

The team's Stage 1 contribution is the **analyst-layer guardrails**. The four
analysts (market, sentiment, news, fundamentals) now produce a deterministic
quality envelope in addition to their reports. The envelope records the
data-plane status, findings, coverage and provenance; parallel writes are merged
by a state reducer and surfaced to downstream consumers through
`state["analyst_quality"]` and `render_quality_summary(state)`. The layer checks
degradation (D-2/D-3), unsourced data (D-4) and currency consistency (ID-3),
persists quality files, supports a fully inert disabled mode, keeps analyst
exceptions fail-closed, and compacts send-time context without changing the
state/checkpoint or the report bytes.

## 2. Team composition and relative contributions

The team's approved membership details and relative contribution weights have
not been consolidated in this report. The Stage 3 author details below are
recorded in `docs/stage03/Stage03_Author_EN.md`. Other member details and all
weights remain pending team confirmation. The course uses an average
contribution of 1.0, with lower or higher weights reflecting the team's agreed
assessment.

| Member | Student ID | Main responsibilities | Relative contribution |
|---|---|---|---|
| Pending team confirmation | Pending team confirmation | Stage 1 analyst guardrails: requirements, ADR, implementation, tests, CI | Not recorded |
| Pending team confirmation | Pending team confirmation | Stage 2 researchers / Research Manager | Not recorded |
| CUN Zhuohong | 60580313 | Stage 3 trader / risk debate | Not recorded |
| Pending team confirmation | Pending team confirmation | Stage 4 portfolio manager / memory | Not recorded |
| Pending team confirmation | Pending team confirmation | Stage 5 audit / baseline / reporting | Not recorded |

The final contribution assessment requires agreed weights that sum to the
number of members, supported by commits, reviews and transcripts. That
assessment remains outstanding in this review draft.

## 3. Software engineering process

### 3.1 Requirements engineering

We used a machine-readable requirements registry
(`docs/req/requirements.yaml`) validated against `docs/req/req-schema.json`. Each
entry follows the course's Appendix M catalogue: official ID prefixes
(`REQ-FR-*`, `REQ-INV-*`, `ARCH-EA-*`, `REQ-COST-*`, `REQ-GOV-*`), a fit
criterion of the form **metric + threshold + verification**, a MoSCoW priority,
an explicit `depends_on` list and an explicit trade-off. The original Stage 1
registry contains 24 requirements: 10 functional, 1 cost, 8 invariant,
2 architectural constraint and 3 governance entries. The shared registry now
retains those entries and appends 18 Stage 3 requirements, for 42 in total.
Appendix A retains the Stage 1 counts.

The requirements were not written once and frozen. A structured audit against
the design report, the team's Stage 2–5 documents and the Appendix M review
material closed eight gaps: D-1 was split into recording (`REQ-FR-009`) and
classification (`REQ-FR-001`); disabled mode (`REQ-FR-010`), the platform
boundary (`ARCH-EA-002`) and render fidelity (`REQ-INV-008`) were added;
FR-006/007/008 were clarified; and the deferred scope (prompt-injection,
temporal consistency, other ID checks, and the removed D-5) was documented
instead of silently omitted.

### 3.2 Architecture

ADR-002 records the chosen architecture: a **purely additive** `analyst_quality`
state key with a merge reducer, plus one key in each analyst subgraph's export
whitelist. The alternatives (an in-process registry; wrapping a parent-graph
node) were evaluated and rejected because they lose checkpoint persistence or
expand the graph-layer surface. The decision deliberately freezes the platform
boundary (`dataflows/**`, `llm_clients/**`, `agents/tools.py`,
`agents/structured.py`, `cli/**`, `default_config.py`) and keeps
`TOOLS`, `WRAP_UP`, `create_*_analyst(llm)` and
`take_turn(prompt, llm, tools, messages)` unchanged.

The layer is delivered as one package (`src/tradingagents/guardrails/`) with one
responsibility per module: ledger and prefetch staging, envelope contract,
deterministic checks, evidence/currency resolution, send-time compaction,
grading wrapper, policy and rendering. Import direction is one-way:
analysts → guardrails → standard library/dataflows; guardrails does not import
the graph, the agent state or other agent modules.

### 3.3 Test-first development and human supervision

Every feature followed the Test Approval Gate:

1. write the failing tests for the next small requirement;
2. run them and show the expected red state;
3. obtain supervisor approval and commit the tests;
4. implement the minimal code;
5. run lint and the full offline suite; report the diff and results;
6. the supervisor reviews and commits.

The supervisor rejected three render-fidelity tests because they only
substring-matched the whole summary block, and required table-row parsing with
per-row Status/Flags assertions. Review also found two real defects before
merge: the wrapper initially read only the current node's messages and missed
tool results held in `state`; and `take_turn` initially compacted only normal
turns, not the final WRAP-UP report turn. Both were covered by regression tests
before the fixes. A CI-only `I001` import-order failure also exposed that a
cached local `ruff check .` can mask issues; the team now uses
`ruff check --no-cache .` locally.

### 3.4 Verification

Verification has three tiers:

- **Structural**: `ruff check --no-cache .`, `pip check`, `compileall`, the
  export-surface gate and the permission/frozen-path gate.
- **Regression**: the complete offline suite. The historical Stage 1 snapshot
  recorded 1715 passed and three known macOS-only `test_cache_writes` failures
  caused by the missing `errno.EDEADLOCK` (DEBT-001). Current integrated-source
  results, interpreter versions and platform qualifications are recorded
  separately in `docs/stage03/governance/delivery-manifest.json`.
- **Behavioural**: fixed-sample positive/negative tests for every requirement
  and invariant, including a full offline scripted graph run that asserts four
  quality envelopes and four persisted quality files.

The trace matrix maps every requirement to its enforcing component, test and
runtime monitor. Invariants have dedicated tests that fail when the invariant is
violated (report bytes, export surface, fail-closed, render safety, key
stability, parallel merge, missing-not-healthy, render fidelity).

### 3.5 CI blocking gates

The GitHub workflow implements the six D7 gates: test approval (commit-order
check), static analysis/contract/API-surface/permission checks, requirements
schema validation, prompt semantic-evaluation gate, full regression suite, and
the AI-use log gate. Branch protection must additionally require the `checks`
job and human review for safety-critical paths; that part is a repository
setting.

## 4. Process quality evidence

### 4.1 Requirement volatility and ambiguity

- The 24 Stage 1 requirements retain their verified registry status; the Stage 1 cost requirement is REQ-COST-001 (send-time compaction). The 18 appended Stage 3 requirements have their own implementation and verification references.
- The audit split one ambiguous requirement (D-1) into recording and
  classification, and removed D-5 after evidence showed the observed stall was a
  provider issue rather than a code defect.
- The boundary between Stage 1 and downstream integration is documented: the
  downstream one-line `render_quality_summary` calls belong to the Stage 2/3/4
  owners because those paths are frozen for Stage 1.

### 4.2 Defect trends

| Defect | Detection | Class | Fix |
|---|---|---|---|
| Wrapper missed tool results stored in state | Supervisor review against the real node shape | Hidden dependency | Merge state + result histories with dedupe; regression test |
| WRAP-UP turn was not compacted | Supervisor review of `take_turn` | Coverage gap | Move compaction to function entry; regression test |
| CI `I001` masked by local ruff cache | GitHub CI | Environment/process | Import fix; use `ruff --no-cache` locally |
| Three macOS-only lock tests | Local baseline | Environment/test portability | DEBT-001; do not modify tests |

### 4.3 Co-evolution of artifacts

Requirements, ADR, invariants, trace matrix, review memos, debt register, bug
diary, CI gates and the AI-use log were updated in the same sprint as the code.
The inherited AI-use entries identify opencode and
`cityu/CS5351/DeepSeek-V4-Flash`. The appended Stage 3 entry identifies an actual
OpenCode session using `personal-deepseek/deepseek-v4-flash` for usage-record
review and cleanup. It does not establish authorship of earlier Stage 3
implementation work. Erroneous imported provider records remain removed
following the owner's attestation; the supplied Stage 1 transcript does not
establish Stage 3 tool or model usage.
The review memo records each verdict; the annotated D5 transcript marks
Stage 1 human interventions and their rationale.

### 4.4 What human oversight caught that the agent did not

- Three weak render-fidelity assertions that would have passed a stub.
- The result-first ledger bug that would have made D-1/D-2 blind in production.
- The missing WRAP-UP compaction that would have defeated half of the cost
  saving on the largest send.
- A cached-lint false green that only fresh CI exposed.
- Scope drift risks: the agent was stopped from expanding into frozen layers,
  and the downstream integration boundary was assigned to the owning stages.

## 5. Individual reflections

The individual reflections have not been supplied for this report. This
deliverable requires a 300–500 word reflection per member, identified by name
and student ID. Each reflection records that member's own contributions,
supervision decisions and lessons from the work. This section remains
incomplete until those accounts are supplied by the team.

## 6. AI use and transcripts

- `docs/ai-use-log.yaml`: shared records of agent, model, session, changed paths,
  verification and human review. Every retained entry is an OpenCode/DeepSeek
  entry with a non-empty session.
- `docs/stage03/governance/ai-use-log.yaml`: Stage 3 module record. The erroneous
  imported provider records were removed on 2026-11-17 at the owner's
  attestation. One independently verified OpenCode/DeepSeek session is now
  recorded for usage-record cleanup only.
- `docs/code-governance/stage3-imported-records.json`: the erroneous imported
  provider evidence was cleared on 2026-11-17; no replacement is claimed.
- `transcripts/60249509-qiutian.md` and the raw
  `transcripts/ses_e5b6c3632ffek0gbuvm3op7JDQ.json`: the annotated OpenCode
  session identifying CityU DeepSeek for Stage 1. It does not cover Stage 3.
- The unchanged shared AI-use checker requires the designated OpenCode/DeepSeek
  identity. The 68 inherited master entries satisfy it. The verified Stage 3
  entry uses its actual personal-provider identifier, which does not satisfy
  the checker's fixed CityU identifier. That policy mismatch and the incomplete
  earlier Stage 3 session evidence remain outstanding.
- `AGENTS.md`, `Prompt.md`, `.opencode/rules.md`, `.agent/rules.md`: the
  coding-agent governance and launch prompt.

## 7. Limitations and future work

- The semantic-evaluation gate blocks unapproved `prompts/` changes and requires a
  new EVA PASS plus a prompt-version bump; no prompt change was made in this
  iteration, so no model-based evaluation was required.
- The first-version audit does not cover analyst data-plane degradation (team
  decision, DEBT-004).
- Quality-file persistence uses the results directory; downstream prompt
  injection is owned by the consuming stages.
- The report length is well below the 10,000-word / 15-page target until the team
  adds member sections and reflections.

## Appendix A — Stage 1 requirement counts

| Type | Count |
|---|---:|
| Functional (`REQ-FR-*`) | 10 |
| Cost (`REQ-COST-*`) | 1 |
| Invariant (`REQ-INV-*`) | 8 |
| Architectural constraint (`ARCH-EA-*`) | 2 |
| Governance (`REQ-GOV-*`) | 3 |
| **Total** | **24** |

## Appendix B — Historical Stage 1 verification snapshot

- `ruff check --no-cache .`: pass
- `python -m pytest test/offline`: 1715 passed; 3 known macOS-only failures
- D7 gate scripts at that baseline: schema (24 requirements), exports, test
  approval, semantic gate, AI-use log and permissions passed locally.

These retained results describe the Stage 1 baseline. They do not establish
acceptance of the current integrated branch. Current run records and the
actual pull-request checks must be read separately, including the outstanding
course-session and source-owner review requirements described in section 6.
