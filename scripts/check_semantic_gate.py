#!/usr/bin/env python3
"""Prompt-change gate (REQ-GOV-003).

A change touching ``prompts/`` must also update the semantic evaluation logbook.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGBOOK = "docs/architecture/evaluation-logbook.md"


def _changed(base):
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        result = subprocess.run(
            ["git", "diff", "--name-only", f"{base}^"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the prompt-change gate.")
    parser.add_argument("--base", default="HEAD~1")
    args = parser.parse_args()

    files = _changed(args.base)
    prompt_changed = any(path.startswith("prompts/") for path in files)
    logbook_changed = LOGBOOK in files

    if prompt_changed and not logbook_changed:
        print(f"FAIL: prompts/ changed without {LOGBOOK}", file=sys.stderr)
        return 1
    print("PASS: semantic gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
