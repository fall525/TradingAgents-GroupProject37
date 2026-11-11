#!/usr/bin/env python3
"""Prompt-change gate (REQ-GOV-003).

A prompt change is a requirement change. When ``prompts/`` changes, or when an
analyst prompt block changes, the change must also:

1. update ``docs/architecture/evaluation-logbook.md`` with a new ``EVA-`` entry;
2. include a ``prompts/prompt_v*.yaml`` version-file change;
3. record ``Verdict: PASS`` for the new evaluation.

The prompt block is embedded in the analyst modules, so a heuristic detects
changed prompt-looking lines (a system-message / instruction line) while an
ordinary import or wiring change in the same file does not trigger the gate.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGBOOK = "docs/architecture/evaluation-logbook.md"

PROMPT_SOURCES = (
    "src/tradingagents/agents/analysts/market_analyst.py",
    "src/tradingagents/agents/analysts/news_analyst.py",
    "src/tradingagents/agents/analysts/fundamentals_analyst.py",
    "src/tradingagents/agents/analysts/sentiment_analyst.py",
)
PROMPT_LINE_HINTS = (
    "You are a",
    "system_message",
    "Make sure to append",
    "Write a very detailed",
    "Provide specific, actionable",
    "Use the available tools",
)
VERSION_FILE = re.compile(r"^prompts/prompt_v\d+\.\d+\.yaml$")
PASS_VERDICT = re.compile(r"Verdict\**\s*:\s*\**\s*PASS\b", re.IGNORECASE)


def _git(*args):
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


def _changed(base):
    result = _git("diff", "--name-only", f"{base}...HEAD")
    if result.returncode != 0:
        result = _git("diff", "--name-only", f"{base}^")
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _diff(base):
    result = _git("diff", "--unified=0", f"{base}...HEAD")
    if result.returncode != 0:
        result = _git("diff", "--unified=0", f"{base}^")
    return result.stdout if result.returncode == 0 else ""


def _added_lines(diff_text: str) -> list[str]:
    return [
        line[1:]
        for line in diff_text.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]


def prompt_changed(files, diff_text: str) -> bool:
    """Whether this change touches a prompt version file or an embedded prompt block."""
    if any(path.startswith("prompts/") for path in files):
        return True
    if not any(path in PROMPT_SOURCES for path in files):
        return False
    added = _added_lines(diff_text)
    return any(hint in line for line in added for hint in PROMPT_LINE_HINTS)


def gate_errors(files, diff_text: str) -> list[str]:
    """The gate violations for a change; empty means the gate passes."""
    if not prompt_changed(files, diff_text):
        return []

    errors = []
    if LOGBOOK not in files:
        errors.append(f"prompt changed without updating {LOGBOOK}")
    if not any(VERSION_FILE.match(path) for path in files):
        errors.append("prompt changed without a prompts/prompt_v*.yaml version bump")

    added = "\n".join(_added_lines(diff_text))
    if "EVA-" not in added:
        errors.append("no new EVA- evaluation entry in the logbook diff")
    if not PASS_VERDICT.search(added):
        errors.append("the new evaluation entry does not record Verdict: PASS")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the prompt-change gate.")
    parser.add_argument("--base", default="HEAD~1")
    args = parser.parse_args()

    files = _changed(args.base)
    diff_text = _diff(args.base)
    errors = gate_errors(files, diff_text)

    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: semantic gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
