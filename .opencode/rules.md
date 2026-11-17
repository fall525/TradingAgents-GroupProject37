# opencode Behaviour Rules (Always On)

> Always-on rules for the coding agent. Where this file and `AGENTS.md` disagree, `AGENTS.md` wins.

1. **Session start**: read `AGENTS.md`, then follow its §2 reading order before writing any code.
2. **Plan gate**: first produce an execution plan (traceability / interface / scope / testing / steps) and **stop for human approval**; do not edit files before approval.
3. **Tests first**: for each step, write failing tests first, submit them, and obtain human approval before implementing (Test Approval Gate).
4. **Scope discipline**: write only in the paths allowed by `AGENTS.md` §4; never touch frozen paths; if a frozen path must change, **stop and report**.
5. **Export surface**: keep `TOOLS`, `WRAP_UP`, `create_*_analyst`, and `take_turn` signatures unchanged; never rewrite report text.
6. **Fail-closed**: analyst runtime exceptions are not absorbed and never become degraded reports.
7. **Verification**: after every change run `ruff check .` and `python -m pytest test/offline`; existing tests must show zero regression.
8. **No commits**: never run `git commit`, `git push`, force-push, or create a PR; the supervisor commits after review.
9. **No network**: tests must not use the network, real APIs, or credentials; do not add third-party dependencies.
10. **Documentation discipline**: `docs/**`, `AGENTS.md`, `Prompt.md`, and `prompts/**` are human-maintained and read-only for the agent; report documentation gaps.
11. **AI-use log**: for any change to `src/**`, `test/**`, or `prompts/**`, remind the supervisor to update `docs/ai-use-log.yaml` (agent, model, session, paths, verification, human review).
12. **Stop conditions**: if requirements conflict with code, the plan is infeasible, or scope must expand, stop and provide the minimal viable alternative.
