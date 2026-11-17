# Evaluation Logbook

> Records human evaluation evidence for semantic changes, especially prompt changes. Course rule: a prompt change is a requirement change and must be reviewed, tested, and re-approved.

## Template

```
### EVA-YYYY-MM-DD-NN — <change title>
- Related requirements:
- Change (prompt / model / threshold):
- Evaluation set (fixed samples / real model):
- Metrics and thresholds:
- Result:
- Reviewer:
- Verdict: PASS / CHANGES REQUIRED / REJECT
- Notes (limitations, uncovered cases):
```

---

## Current Status

- **Baseline prompt set v1.1 is registered** in `prompts/prompt_v1.1.yaml`; no analyst prompt text changed in this iteration.
- Any future prompt change must add a new `EVA-` entry with a PASS verdict and bump `prompts/prompt_v*.yaml`; `scripts/check_semantic_gate.py` blocks the change otherwise.
- Offline deterministic tests are not a substitute for the semantic evaluation of a prompt change.

## EVA-2026-11-11-01 — Baseline prompt set v1.1

- **Related requirements**: REQ-GOV-003.
- **Change (prompt / model / threshold)**: None. This entry registers the current analyst prompt sources and the evaluation policy; it does not change prompt text, model or thresholds.
- **Evaluation set (fixed samples / real model)**: Not executed for this baseline (no semantic change). Future prompt changes must use a fixed set of at least 6 ticker/date cases and record the model identifier.
- **Metrics and thresholds**: Future changes must record faithfulness/relevance or structural quality metrics with explicit thresholds, plus a report-length/format check where applicable; a prompt change cannot take effect until the recorded verdict is PASS.
- **Result**: Baseline recorded; no model run was required because no prompt changed.
- **Reviewer**: qiutian.
- **Verdict**: **PASS (baseline; no prompt change)**.
- **Notes**: The gate is enforced in CI. `prompts/prompt_v1.0.yaml` is the superseded baseline; `prompts/prompt_v1.1.yaml` is the active manifest. Any edit to `prompts/` or to an analyst prompt block must add a new EVA entry with a PASS verdict and a version-file change.

## Evaluation Principles

- Offline deterministic tests cannot replace semantic evaluation;
- The evaluation must fix the input and configuration and record the model identifier;
- A prompt change that takes effect without evaluation is a violation (see `AGENTS.md` §9).
