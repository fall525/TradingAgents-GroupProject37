#!/usr/bin/env python3
"""Check the AI-use log gate (REQ-GOV-002).

Given a base ref, compute the files changed as ``git diff --name-only BASE...HEAD``
(falling back to ``BASE^`` if the merge-base form fails). If any triggering path
changed but ``docs/ai-use-log.yaml`` did not, exit 1. Every log entry must carry
the project's agent, model and session.

Prints the number of log entries.
"""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = "docs/ai-use-log.yaml"

TRIGGERS = ("src/", "test/", "scripts/", "prompts/", "AGENTS.md", ".opencode/", ".agent/",
            ".github/", "docs/req/", "docs/architecture/")

EXPECTED_AGENT = "opencode"
EXPECTED_MODEL = "cityu/CS5351/DeepSeek-V4-Flash"


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def changed_files(base: str) -> list[str]:
    result = _git("diff", "--name-only", f"{base}...HEAD")
    if result.returncode != 0:
        result = _git("diff", "--name-only", f"{base}^")
    if result.returncode != 0:
        result = _git("diff", "--name-only", "HEAD^")
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the AI-use log gate.")
    parser.add_argument("--base", default="HEAD~1", help="base ref to diff against")
    args = parser.parse_args()

    data = yaml.safe_load((ROOT / LOG_PATH).read_text(encoding="utf-8")) or {}
    entries = data.get("entries") or []

    problems = []
    for entry in entries:
        if entry.get("agent") != EXPECTED_AGENT:
            problems.append(f"{entry.get('id')}: agent != {EXPECTED_AGENT}")
        if entry.get("model") != EXPECTED_MODEL:
            problems.append(f"{entry.get('id')}: model != {EXPECTED_MODEL}")
        session = entry.get("session")
        if not isinstance(session, str) or not session.strip():
            problems.append(f"{entry.get('id')}: session must be a non-empty string")

    files = changed_files(args.base)
    triggering = [path for path in files if path.startswith(TRIGGERS) or path == "AGENTS.md"]
    log_changed = LOG_PATH in files

    if triggering and not log_changed:
        print("AI-use log gate FAILED: triggering paths changed but log not updated:", file=sys.stderr)
        for path in triggering:
            print(f"  {path}", file=sys.stderr)

    if problems:
        print("AI-use log entry validation FAILED:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)

    if triggering and not log_changed or problems:
        return 1

    print(f"{len(entries)} log entries valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
