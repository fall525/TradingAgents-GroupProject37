#!/usr/bin/env python3
"""Validate use-record structure, provenance and committed change coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from functools import cache
from math import isfinite
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = "docs/ai-use-log.yaml"
PROJECT = "CS5351 TradingAgents Group Project 37"
TRIGGERS = ("src/", "test/", "scripts/", "prompts/", ".opencode/", ".agent/",
            ".github/", "docs/req/", "docs/architecture/")


class GateError(ValueError):
    """A safe diagnostic for an audit that could not be established."""


class StrictLoader(yaml.SafeLoader):
    """Do not silently overwrite duplicate audit keys."""


def _mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in result
        except TypeError:
            raise GateError("YAML mapping keys must be scalar values") from None
        if duplicate:
            raise GateError("YAML contains a duplicate mapping key")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False,
                              env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, ValueError):
        raise GateError("Git could not read the repository") from None


def _checked_git(*args):
    result = _git(*args)
    if result.returncode:
        raise GateError("Git could not establish the requested committed comparison")
    return result.stdout


def _comparison(base):
    if not _nonblank(base):
        raise GateError("A nonblank comparison base is required")
    top = os.fsdecode(_checked_git("rev-parse", "--show-toplevel")).strip()
    if Path(top).resolve() != ROOT.resolve():
        raise GateError("The checker must belong to the Git working-tree root")
    base_sha = _checked_git("rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode().strip()
    head = _checked_git("rev-parse", "--verify", "--end-of-options", "HEAD^{commit}").decode().strip()
    ancestor = _checked_git("merge-base", base_sha, head).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", ancestor):
        raise GateError("Git did not provide a valid merge base")
    raw = _checked_git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z",
                       ancestor, head, "--")
    return ancestor, head, [os.fsdecode(item) for item in raw.split(b"\0") if item]


def _repo_path(value):
    if (not _nonblank(value) or value != value.strip() or "\\" in value or ":" in value
            or any(ord(c) < 32 for c in value)):
        return False
    path = PurePosixPath(value)
    return (bool(path.parts) and not path.is_absolute() and value == path.as_posix()
            and all(part not in {".", "..", ""} for part in path.parts))


def _working_bytes(relative):
    if not _repo_path(relative):
        raise GateError("An evidence path is not a normalized repository-local path")
    path = ROOT
    for part in PurePosixPath(relative).parts:
        path /= part
        if path.is_symlink():
            raise GateError("Audit files and their parent directories must not be symlinks")
    try:
        if not path.is_file():
            raise GateError("A required audit file is missing")
        return path.read_bytes()
    except OSError:
        raise GateError("A required audit file could not be read") from None


def _committed_bytes(revision, relative, *, optional=False):
    listing = _checked_git("ls-tree", "-z", "--full-name", revision, "--", relative)
    if not listing:
        if optional:
            return None
        raise GateError("A required audit file is absent from the committed revision")
    items = [item for item in listing.split(b"\0") if item]
    if len(items) != 1:
        raise GateError("An audit path must identify one committed regular file")
    try:
        header, path = items[0].split(b"\t", 1)
        mode, kind, _ = header.split(b" ")
    except ValueError:
        raise GateError("Git returned invalid audit-file metadata") from None
    if mode not in {b"100644", b"100755"} or kind != b"blob" or os.fsdecode(path) != relative:
        raise GateError("Audit files must be committed regular files, not links or trees")
    return _checked_git("show", f"{revision}:{relative}")


def _yaml(raw):
    try:
        data = yaml.load(raw, Loader=StrictLoader)
    except GateError:
        raise
    except (yaml.YAMLError, UnicodeError, TypeError, ValueError, RecursionError):
        raise GateError("The AI-use log is not valid unambiguous YAML") from None
    if not isinstance(data, dict):
        raise GateError("The AI-use log root must be a mapping")
    return data


def _records(data, *, current):
    if current:
        if data.get("schema_version") != "1.0":
            raise GateError("The AI-use log requires schema_version 1.0")
        if data.get("project") != PROJECT:
            raise GateError("The AI-use log project identity does not match this project")
    entries = data.get("entries")
    if not isinstance(entries, list) or (current and not entries):
        raise GateError("The AI-use log requires a nonempty list of entries")
    records = {}
    for entry in entries:
        if not isinstance(entry, dict) or not _nonblank(entry.get("id")):
            raise GateError("Every audit entry requires a mapping and a nonblank id")
        if entry["id"] in records:
            raise GateError("Audit entry ids must be unique")
        records[entry["id"]] = entry
    return records


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GateError("Evidence JSON contains a duplicate object key")
        result[key] = value
    return result


def _reject_constant(token):
    raise GateError("Nonfinite evidence JSON is not allowed")


def _finite_float(token):
    value = float(token)
    if not isfinite(value):
        raise GateError("Nonfinite evidence JSON is not allowed")
    return value


def _evidence(provenance, head):
    relative, digest = provenance.get("evidence_file"), provenance.get("evidence_sha256")
    if not _repo_path(relative) or not relative.startswith("docs/"):
        raise GateError("Provenance evidence must be a safe repository-local docs file")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise GateError("Provenance evidence requires a SHA-256 digest")
    raw = _working_bytes(relative)
    if raw != _committed_bytes(head, relative):
        raise GateError("Provenance evidence differs from the committed file")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise GateError("Provenance evidence does not match its recorded digest")
    try:
        value = json.loads(raw, object_pairs_hook=_json_object, parse_constant=_reject_constant,
                           parse_float=_finite_float)
    except GateError:
        raise
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise GateError("Provenance evidence is not valid unambiguous JSON") from None
    if not isinstance(value, dict) or value.get("schema_version") != "1.0":
        raise GateError("Provenance evidence requires schema_version 1.0")
    return value


def _same_json(left, right):
    try:
        return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return False


def _provenance(entry, missing, head):
    provenance = entry.get("provenance")
    if not isinstance(provenance, dict):
        raise GateError("Missing metadata requires verified provenance")
    kind = provenance.get("kind")
    value = _evidence(provenance, head)
    if kind == "imported_record":
        if set(provenance) != {"kind", "evidence_file", "evidence_sha256", "record_id"}:
            raise GateError("Imported-record provenance has invalid fields")
        records = value.get("records")
        if not isinstance(records, list):
            raise GateError("Imported evidence requires a records list")
        indexed = {}
        for record in records:
            if (not isinstance(record, dict) or not _nonblank(record.get("id"))
                    or record["id"] in indexed):
                raise GateError("Imported evidence requires unique record ids")
            indexed[record["id"]] = record
        original = indexed.get(entry["id"])
        preserved = {key: item for key, item in entry.items() if key not in {"missing_metadata", "provenance"}}
        if (provenance["record_id"] != entry["id"] or original is None
                or not _same_json(original, preserved)):
            raise GateError("An imported record differs from its preserved original")
    elif kind == "workspace":
        if set(provenance) != {"kind", "reference", "evidence_file", "evidence_sha256"}:
            raise GateError("Workspace provenance has invalid fields")
        reference = provenance["reference"]
        if (not isinstance(reference, str) or not reference.startswith("workspace:")
                or not _nonblank(reference[len("workspace:"):])
                or entry.get("session_kind") != "workspace" or entry.get("session") != reference
                or value.get("reference") != reference or value.get("session_kind") != "workspace"
                or value.get("model_exposure") != "unavailable" or set(missing) != {"model"}
                or entry.get("model") is not None):
            raise GateError("Workspace provenance does not match its explicit local session and missing model")
    else:
        raise GateError("Unknown provenance kind")


def _validate_entry(entry, old, head):
    for key in ("task", "agent", "human_review"):
        if not _nonblank(entry.get(key)):
            raise GateError(f"Every entry requires a nonblank {key}")
    for key in ("changed_paths", "verification"):
        values = entry.get(key)
        if (not isinstance(values, list) or (key == "verification" and not values)
                or not all(_nonblank(value) for value in values)):
            raise GateError(f"Every entry requires a valid {key} list")
    missing = entry.get("missing_metadata", {})
    if (not isinstance(missing, dict) or not set(missing) <= {"model", "session"}
            or not all(_nonblank(reason) for reason in missing.values())
            or ("missing_metadata" in entry and not missing)):
        raise GateError("Missing metadata must identify model or session with nonblank reasons")
    for key in ("model", "session"):
        if key not in entry:
            raise GateError(f"Every entry must explicitly contain {key}")
        if not (_nonblank(entry[key]) or (entry[key] is None and key in missing)):
            raise GateError(f"A missing {key} needs a reason and verified provenance")
    if missing or "provenance" in entry:
        _provenance(entry, missing, head)
    if "session_kind" in entry and (not isinstance(entry["session_kind"], str)
                                   or entry["session_kind"] not in {"provider", "workspace"}):
        raise GateError("Session kind must be provider or workspace")
    if isinstance(entry["session"], str) and entry["session"].startswith("workspace:") and entry.get("session_kind") != "workspace":
        raise GateError("A workspace reference requires an explicit workspace session kind")
    if entry.get("session_kind") == "workspace" and "provenance" not in entry:
        raise GateError("A workspace session requires verified workspace provenance")
    # Preserved legacy descriptions of outside-repository housekeeping are
    # historical information, never glob patterns authorizing this batch.
    if not _same_json(entry, old) and not all(_repo_path(path) for path in entry["changed_paths"]):
        raise GateError("Changed audit records require safe repository-local changed_paths")


def _matches(path, pattern):
    path_parts, pattern_parts = PurePosixPath(path).parts, PurePosixPath(pattern).parts

    @cache
    def match(i, j):
        if i == len(pattern_parts):
            return j == len(path_parts)
        if pattern_parts[i] == "**":
            return match(i + 1, j) or (j < len(path_parts) and match(i, j + 1))
        return (j < len(path_parts) and fnmatchcase(path_parts[j], pattern_parts[i])
                and match(i + 1, j + 1))

    return match(0, 0)


def check(base):
    ancestor, head, files = _comparison(base)
    raw = _working_bytes(LOG_PATH)
    if raw != _committed_bytes(head, LOG_PATH):
        raise GateError("The working AI-use log differs from the committed revision")
    current = _records(_yaml(raw), current=True)
    previous_raw = _committed_bytes(ancestor, LOG_PATH, optional=True)
    previous = _records(_yaml(previous_raw), current=False) if previous_raw is not None else {}
    if not set(previous) <= set(current):
        raise GateError("Previously committed audit record ids must be retained")
    for entry_id, entry in current.items():
        try:
            _validate_entry(entry, previous.get(entry_id), head)
        except GateError as exc:
            raise GateError(f"Entry {entry_id!r}: {exc}") from None
    triggering = [path for path in files if path.startswith(TRIGGERS) or path == "AGENTS.md"]
    if triggering:
        if LOG_PATH not in files:
            raise GateError("Triggering paths changed without a committed AI-use log update")
        changed = [entry for entry_id, entry in current.items()
                   if not _same_json(entry, previous.get(entry_id))]
        if not changed:
            raise GateError("The AI-use log has no new or changed entry for this batch")
        patterns = [path for entry in changed for path in entry["changed_paths"] if _repo_path(path)]
        uncovered = [path for path in triggering if not any(_matches(path, pattern) for pattern in patterns)]
        if uncovered:
            raise GateError("Changed audit records do not cover triggering paths: "
                            + ", ".join(repr(path) for path in uncovered))
    return len(current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD~1", help="An existing commit or ref used for the comparison")
    args = parser.parse_args()
    try:
        count = check(args.base)
    except GateError as exc:
        print(f"AI-use log gate FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"{count} log entries valid for the committed comparison")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
