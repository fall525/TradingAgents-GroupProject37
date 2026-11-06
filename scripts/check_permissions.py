#!/usr/bin/env python3
"""Permission-boundary gate (ARCH-EA-001, ARCH-EA-002).

Checks that ``.opencode/permissions.jsonc`` still defaults to deny and declares
the guardrails/analyst rules, and that a change which touches guardrails/analysts
*and* a frozen platform path is accompanied by an ADR.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERMISSIONS = ROOT / ".opencode" / "permissions.jsonc"

GUARDRAIL_PATHS = ("src/tradingagents/guardrails/", "src/tradingagents/agents/analysts/")
FROZEN_PATHS = (
    "src/tradingagents/dataflows/",
    "src/tradingagents/llm_clients/",
    "src/tradingagents/agents/tools.py",
    "src/tradingagents/agents/structured.py",
    "src/cli/",
    "default_config.py",
)


def _strip_jsonc(text):
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return text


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


def _check_permissions():
    problems = []
    try:
        data = json.loads(_strip_jsonc(PERMISSIONS.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as error:
        return [f"cannot parse {PERMISSIONS.name}: {error}"]

    default = data.get("default", {})
    if default.get("read") != "deny":
        problems.append("default.read must be deny")
    if default.get("write") != "deny":
        problems.append("default.write must be deny")

    rules = data.get("rules", [])
    paths = [rule.get("path", "") for rule in rules if isinstance(rule, dict)]
    if not any("guardrails" in path for path in paths):
        problems.append("no guardrails rule")
    if not any("analysts" in path for path in paths):
        problems.append("no analysts rule")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the permission boundary.")
    parser.add_argument("--base", default="HEAD~1")
    args = parser.parse_args()

    problems = _check_permissions()

    files = _changed(args.base)
    touches_guardrails = any(path.startswith(GUARDRAIL_PATHS) for path in files)
    touches_frozen = any(path.startswith(FROZEN_PATHS) for path in files)
    touches_adr = any(path.startswith("docs/architecture/adr/") for path in files)
    if touches_guardrails and touches_frozen and not touches_adr:
        problems.append("guardrails and frozen platform paths changed without an ADR")

    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    print("PASS: permissions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
