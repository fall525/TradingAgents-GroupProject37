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

- No semantic evaluation has been executed yet.
- Pending item: **REQ-COST-002 (X-2 report length budget)** — before modifying the three tool-using analyst prompts, register the evaluation plan here (fixed samples + metrics + thresholds), obtain approval, then change the prompts and increment the `prompts/prompt_v*.yaml` version.

## Evaluation Principles

- Offline deterministic tests cannot replace semantic evaluation;
- The evaluation must fix the input and configuration and record the model identifier;
- A prompt change that takes effect without evaluation is a violation (see `AGENTS.md` §9).
