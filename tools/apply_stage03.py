"""Check and apply one compatible Stage 3 patch to a clean personal Git branch."""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import subprocess
from pathlib import Path

PATCHES = ("stage03.patch",)
CONFIG_PATH = "src/tradingagents/default_config.py"
CONFIG_KEYS = ("stage3_voting_enabled", "stage3_vote_weights", "stage3_evidence_policy")
ENV_KEYS = ("TRADINGAGENTS_STAGE3_VOTING_ENABLED", "TRADINGAGENTS_STAGE3_EVIDENCE_POLICY")


def git(repo, *args, input_text=None):
    # Binary stdin prevents Windows text pipes from changing patch LF to CRLF.
    payload = None if input_text is None else input_text.encode("utf-8")
    result = subprocess.run(["git", *args], cwd=repo, input=payload,
                            capture_output=True, check=False)
    return subprocess.CompletedProcess(
        result.args, result.returncode,
        result.stdout.decode("utf-8"), result.stderr.decode("utf-8", errors="replace"),
    )


def _config_dicts(source):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        raise ValueError("Shared config is not valid Python. Review it with its owner.") from None
    env = [node.value for node in tree.body if isinstance(node, ast.Assign)
           and any(isinstance(t, ast.Name) and t.id == "_ENV_OVERRIDES" for t in node.targets)]
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name == "build_default_config"]
    defaults = []
    if len(functions) == 1:
        for node in ast.walk(functions[0]):
            if (isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Name)
                    and node.value.func.id == "_apply_env_overrides" and len(node.value.args) == 1):
                defaults.append(node.value.args[0])
    if len(env) != 1 or len(defaults) != 1 or not all(isinstance(n, ast.Dict) for n in [*env, *defaults]):
        raise ValueError("Shared config layout changed. Review it with its owner.")
    result = {}
    for name, node in [("defaults", defaults[0]), ("env", env[0])]:
        keys = [key.value if isinstance(key, ast.Constant) and isinstance(key.value, str)
                else None for key in node.keys]
        if None in keys or len(keys) != len(set(keys)):
            raise ValueError("Shared config has duplicate or dynamic keys. Review it manually.")
        result[name] = (node, dict(zip(keys, node.values, strict=True)))
    return result


def _position(source, lineno, byte_column):
    lines = source.splitlines(keepends=True)
    return sum(len(line) for line in lines[:lineno - 1]) + len(
        lines[lineno - 1].encode("utf-8")[:byte_column].decode("utf-8"))


def merge_shared_config(current, desired):
    """Insert only owned literal entries, without executing either configuration."""
    wanted = _config_dicts(desired)
    merged = current
    for name, required in [("defaults", CONFIG_KEYS), ("env", ENV_KEYS)]:
        node, entries = _config_dicts(merged)[name]
        authoritative = wanted[name][1]
        additions = []
        for key in required:
            if key not in authoritative:
                raise ValueError("The delivery has an incomplete Stage 3 configuration")
            value = ast.literal_eval(authoritative[key])
            if key in entries:
                existing = ast.literal_eval(entries[key])
                if type(existing) is not type(value) or existing != value:
                    raise ValueError("Existing Stage 3 defaults conflict. Review them before merging.")
            else:
                additions.append((key, value))
        if not additions:
            continue
        lines = merged.splitlines(keepends=True)
        closing = lines[node.end_lineno - 1]
        before_brace = closing.encode("utf-8")[:node.end_col_offset - 1].decode("utf-8")
        if before_brace.strip() or closing[len(before_brace):len(before_brace) + 1] != "}":
            raise ValueError("Shared config dictionaries need a separate closing line")
        if node.values:
            last = node.values[-1]
            end = _position(merged, last.end_lineno, last.end_col_offset)
            if not merged[end:].lstrip().startswith(","):
                merged = merged[:end] + "," + merged[end:]
        node, _ = _config_dicts(merged)[name]
        insert_at = sum(len(line) for line in merged.splitlines(keepends=True)[:node.end_lineno - 1])
        indent = before_brace + "    "
        addition = "".join(f"{indent}{key!r}: {value!r},\n" for key, value in additions)
        merged = merged[:insert_at] + addition + merged[insert_at:]
    _config_dicts(merged)
    return merged


def _without_config(patch):
    sections = re.split(r"(?m)(?=^diff --git a/)", patch)
    header = f"diff --git a/{CONFIG_PATH} b/{CONFIG_PATH}\n"
    return "".join(part for part in sections if not part.startswith(header))


def select_patch(repo, package):
    for name in PATCHES:
        path = package / name
        if path.is_file() and git(repo, "apply", "--check", str(path)).returncode == 0:
            return name, path.read_text(encoding="utf-8"), False
    config_file = repo / CONFIG_PATH
    desired_file = package / "repo_overlay" / CONFIG_PATH
    if not config_file.is_file() or not desired_file.is_file():
        raise ValueError("No supplied baseline matches. No files were written. Compare shared changes.")
    current = config_file.read_text(encoding="utf-8")
    desired = desired_file.read_text(encoding="utf-8")
    for name in PATCHES:
        path = package / name
        if not path.is_file():
            continue
        patch = path.read_text(encoding="utf-8")
        without = _without_config(patch)
        if without == patch or not without.strip():
            continue
        if git(repo, "apply", "--check", "-", input_text=without).returncode:
            continue
        merged = merge_shared_config(current, desired)
        config_diff = "".join(difflib.unified_diff(
            current.splitlines(keepends=True), merged.splitlines(keepends=True),
            fromfile=f"a/{CONFIG_PATH}", tofile=f"b/{CONFIG_PATH}"))
        combined = without + (f"diff --git a/{CONFIG_PATH} b/{CONFIG_PATH}\n" + config_diff
                              if config_diff else "")
        if git(repo, "apply", "--check", "-", input_text=combined).returncode == 0:
            return name, combined, True
    raise ValueError("No supplied baseline matches. No files were written. Compare shared changes.")


def run(repo, package, apply=False):
    repo, package = Path(repo).resolve(), Path(package).resolve()
    root = git(repo, "rev-parse", "--show-toplevel")
    if root.returncode or Path(root.stdout.strip()).resolve() != repo:
        raise ValueError("--repo must identify the Git working-tree root")
    status = git(repo, "status", "--porcelain")
    if status.returncode or status.stdout.strip():
        raise ValueError("Working tree is not clean. Preserve existing work before applying a patch.")
    selected, patch_text, shared_config = select_patch(repo, package)
    if apply:
        branch = git(repo, "branch", "--show-current")
        if branch.returncode or not branch.stdout.strip() or branch.stdout.strip() in {"main", "master", "develop"}:
            raise ValueError("Create a personal feature branch before applying the patch")
        result = git(repo, "apply", "-", input_text=patch_text)
        if result.returncode:
            raise ValueError("Patch application was rejected. No forced or partial application was requested.")
    return {"status": "applied" if apply else "check_passed", "patch": selected,
            "shared_config_merge": shared_config,
            "remote_operations": [], "next_step": "Run offline verification and review the staged diff"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--apply", action="store_true", help="Apply after all checks pass")
    args = parser.parse_args()
    try:
        result = run(args.repo, args.package, args.apply)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
