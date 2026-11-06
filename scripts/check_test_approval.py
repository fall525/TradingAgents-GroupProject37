#!/usr/bin/env python3
"""Test Approval Gate (REQ-GOV-001).

A ``feat:`` commit that adds guardrails code must be preceded by a ``test:``
commit that adds a ``test/offline/test_guardrails_*.py`` file. Walks BASE..HEAD in
chronological order and fails on the first feature edit before any approval test.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TEST_PREFIX = "test/offline/test_guardrails_"
FEATURE_PATHS = (
    "src/tradingagents/guardrails/",
    "src/tradingagents/agents/analysts/",
    "src/tradingagents/agents/state.py",
    "src/tradingagents/graph/setup.py",
)


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def _commits(base):
    result = _git("log", "--reverse", "--format=COMMIT %H %s", "--name-only", f"{base}..HEAD")
    if result.returncode != 0:
        return []
    commits = []
    current = None
    for line in result.stdout.splitlines():
        if line.startswith("COMMIT "):
            _, sha, subject = line.split(" ", 2)
            current = {"sha": sha, "subject": subject, "files": []}
            commits.append(current)
        elif line.strip() and current is not None:
            current["files"].append(line.strip())
    return commits


def _approved_tests_at_base(base: str) -> bool:
    """Guardrails tests already merged in the base count as approved."""
    result = _git("ls-tree", "-r", "--name-only", base, "--", "test/offline")
    if result.returncode != 0:
        return False
    return any(
        line.strip().startswith(TEST_PREFIX) for line in result.stdout.splitlines()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the test-approval gate.")
    parser.add_argument("--base", default="HEAD~1")
    args = parser.parse_args()

    approved = _approved_tests_at_base(args.base)
    for commit in _commits(args.base):
        subject = commit["subject"]
        files = commit["files"]
        is_test = subject.startswith("test:")
        is_feat = subject.startswith("feat:")
        touches_approval_test = any(path.startswith(TEST_PREFIX) for path in files)
        touches_feature = any(path.startswith(FEATURE_PATHS) for path in files)

        if is_test and touches_approval_test:
            approved = True
        if is_feat and touches_feature and not approved:
            print(
                f"FAIL: feat commit {commit['sha'][:8]} ({subject}) touches guardrails "
                "before any approved test commit",
                file=sys.stderr,
            )
            return 1

    print("PASS: test approval order")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
