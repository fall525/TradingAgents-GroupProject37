"""Read-only aggregation of frozen BAS-001 experiment artifacts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from datetime import date
from pathlib import Path, PureWindowsPath
from statistics import mean, median
from tempfile import NamedTemporaryFile

from tradingagents.agents.rating import RATING_REVIEW, RATINGS_5_TIER
from tradingagents.dataflows.router import TOOLS_CATEGORIES
from tradingagents.memory.log import TradingMemoryLog

_OUTCOMES = ("success", "review_required", "failed", "interrupted")
_DIRECTIONS = {"Buy": 1, "Overweight": 1, "Underweight": -1, "Sell": -1}
OUTPUT_NAMES = ("baseline_manifest.json", "baseline_cases.csv", "baseline_summary.md")
_FIXED_CONFIG = {"asset_type": "stock", "research_rounds": 1, "risk_rounds": 1,
                 "holding_period_trading_days": 5, "benchmark": "SPY"}
_LABEL_SETTINGS = ("provider", "model", "vendor", "language", "decision_log_seed")
_CONFIG_KEYS = _FIXED_CONFIG.keys() | set(_LABEL_SETTINGS) | {
    "analysts", "llm_max_retries", "llm_timeout_seconds", "checkpoint_policy",
}
_SENSITIVE = re.compile(r"sk-|password|authorization|bearer|api[_ -]?key|secret", re.I)


def _label(value, field, pattern=r"[A-Za-z0-9][A-Za-z0-9_. /,+^-]{0,159}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value) or _SENSITIVE.search(value):
        raise ValueError(f"Invalid {field}")
    return value


def _object(value, field, required, optional=()):
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - set(optional):
        raise ValueError(f"Invalid {field} fields")
    return value


def _relative(value):
    if (not isinstance(value, str) or not value or PureWindowsPath(value).anchor
            or _SENSITIVE.search(value)
            or any(not re.fullmatch(r"[A-Za-z0-9_. -]+", part) or part.endswith((".", " "))
                   for part in value.split("/"))):
        raise ValueError("Unsafe artifact path")
    return value


def _input_path(root, reference):
    path = (root / _relative(reference)).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Artifact path escapes the manifest directory")
    if path.exists() and not path.is_file():
        raise ValueError("Artifact path must refer to a file")
    return path


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _number(value):
    try:
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            return value
    except OverflowError:
        pass
    return None


def _validate_config(value):
    config = _object(value, "config", _CONFIG_KEYS, {"app_retry_max_attempts"})
    if any(type(config[key]) is not type(expected) or config[key] != expected
           for key, expected in _FIXED_CONFIG.items()):
        raise ValueError("Invalid BAS-001 experiment configuration")
    analysts = config["analysts"]
    if (not isinstance(analysts, list) or len(analysts) != 4
            or sorted(str(name) for name in analysts) != ["fundamentals", "market", "news", "social"]):
        raise ValueError("BAS-001 requires all four analysts")
    for key in _LABEL_SETTINGS:
        setting = config[key]
        if setting is None:
            continue
        if isinstance(setting, dict) and key in {"provider", "model", "vendor"}:
            if not setting or (key != "vendor" and setting.keys() != {"quick", "deep"}):
                raise ValueError(f"Invalid {key} mapping")
            for name, label in setting.items():
                _label(name, f"{key} key", r"[a-z][a-z0-9_]{0,63}")
                _label(label, key)
        else:
            _label(setting, key)
    for key in ("llm_max_retries", "app_retry_max_attempts"):
        if config.get(key) is not None and _count(config[key]) is None:
            raise ValueError(f"Invalid {key}")
    timeout = config["llm_timeout_seconds"]
    if timeout is not None and not _number(timeout):
        raise ValueError("Invalid llm_timeout_seconds")
    if config["checkpoint_policy"] not in (None, "disabled", "fresh-namespace"):
        raise ValueError("Invalid checkpoint_policy")
    return config


def _load_manifest(manifest_path):
    path = Path(manifest_path).resolve()
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise ValueError("Cannot read manifest JSON") from None
    manifest = _object(raw, "manifest", {"schema_version", "batch_id", "git_commit",
                                        "config", "decision_log", "cases"})
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("Unsupported manifest schema_version")
    _label(manifest["batch_id"], "batch_id")
    if manifest["git_commit"] is not None:
        _label(manifest["git_commit"], "git_commit", r"[0-9a-fA-F]{7,64}")
    config = _validate_config(manifest["config"])
    log_path = _input_path(path.parent, manifest["decision_log"])
    if path == log_path:
        raise ValueError("Manifest and decision log must be separate files")
    cases = manifest["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("Manifest requires planned cases")
    ids, keys, run_ids = set(), set(), set()
    sources = {path, log_path}
    inputs = []
    for case in cases:
        _object(case, "case", {"case_id", "ticker", "trade_date"}, {"audit_path", "run_id"})
        case_id = _label(case["case_id"], "case_id", r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
        ticker = _label(case["ticker"], "ticker", r"[A-Z0-9][A-Z0-9.-]{0,31}")
        day = case["trade_date"]
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("Invalid trade_date") from None
        if case_id in ids:
            raise ValueError("Duplicate case_id")
        if (ticker, day) in keys:
            raise ValueError("Ambiguous decision key in manifest")
        ids.add(case_id)
        keys.add((ticker, day))
        reference, run_id = case.get("audit_path"), case.get("run_id")
        if (reference is None) != (run_id is None):
            raise ValueError("audit_path and run_id must be provided together")
        audit_path = None
        if reference is not None:
            _label(run_id, "run_id", r"[A-Za-z0-9_-]{1,80}")
            audit_path = _input_path(path.parent, reference)
            if run_id in run_ids or audit_path in sources:
                raise ValueError("Duplicate audit binding")
            run_ids.add(run_id)
            sources.add(audit_path)
        inputs.append((case, audit_path))
    if run_ids and (manifest["git_commit"] is None or any(config[key] is None for key in _CONFIG_KEYS)):
        raise ValueError("Freeze the experiment configuration before binding audits")
    return manifest, inputs, log_path, sources


def _section(data, key):
    value = data.get(key)
    return value if isinstance(value, dict) else {}


# Manifest key -> the Audit field that can prove it.
# Only fields the Audit really records are compared; anything else stays unverified.
# A Manifest that never declares a key is not penalised for it.
_AUDIT_CONFIG_FIELDS = {
    "research_rounds": "max_debate_rounds",
    "risk_rounds": "max_risk_discuss_rounds",
    "analysts": "analysts",
    "language": "output_language",
    "llm_max_retries": "llm_max_retries",
    "llm_timeout_seconds": "llm_timeout_seconds",
    "app_retry_max_attempts": "app_retry_max_attempts",
}
_TIER_AUDIT_FIELDS = {
    "provider": "{tier}_think_provider",
    "model": "{tier}_think_llm",
}
_UNVERIFIABLE_MARKERS = (None, "not_available")


def _declared_value(declared, tier):
    """A scalar declaration covers both tiers; a mapping names each tier."""
    if tier is None or not isinstance(declared, dict):
        return declared
    if set(declared) != {"quick", "deep"}:
        return None
    return declared[tier]


def _comparable(expected, actual):
    """Return True/False, or None when the Audit value cannot prove either way."""
    if expected is None or actual in _UNVERIFIABLE_MARKERS or isinstance(actual, dict):
        return None
    if type(expected) is bool or type(actual) is bool:
        return actual is expected
    if type(expected) is int and type(actual) is not int:
        return None
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        try:
            return math.isclose(expected, actual, rel_tol=0, abs_tol=0)
        except OverflowError:
            return None
    return actual == expected


def _compare_checkpoint(declared, enabled):
    """disabled/enabled is decisive; fresh-namespace cannot be proven by a flag alone."""
    if declared is None or type(enabled) is not bool:
        return None
    if declared == "disabled":
        return not enabled
    if declared == "fresh-namespace":
        return None if enabled else False
    return None


def _compare_config(declared, audited):
    """Compare declared and recorded configuration without inventing an answer."""
    mismatches, unverifiable = [], []
    for key, field in _AUDIT_CONFIG_FIELDS.items():
        if key not in declared:
            # An optional field the Manifest never declared is not a conflict.
            continue
        expected, actual = declared.get(key), audited.get(field)
        if key == "analysts" and isinstance(expected, list) and isinstance(actual, list):
            expected, actual = sorted(map(str, expected)), sorted(map(str, actual))
        result = _comparable(expected, actual)
        if result is None:
            unverifiable.append(key)
        elif not result:
            mismatches.append(key)
    for key, template in _TIER_AUDIT_FIELDS.items():
        results = []
        for tier in ("quick", "deep"):
            expected = _declared_value(declared.get(key), tier)
            results.append(_comparable(expected, audited.get(template.format(tier=tier))))
        if results.count(False):
            mismatches.append(key)
        if results.count(None):
            unverifiable.append(key)
    vendors = declared.get("vendor")
    recorded_vendors = audited.get("data_vendors")
    recorded_vendors = recorded_vendors if isinstance(recorded_vendors, dict) else {}
    tool_vendors = audited.get("tool_vendors")
    tool_vendors = tool_vendors if isinstance(tool_vendors, dict) else {}
    vendor_results = []
    declared_categories = set()
    if isinstance(vendors, dict):
        # Only declared categories can be checked; extra recorded categories are not a conflict.
        declared_categories = set(vendors)
        vendor_results = [_comparable(label, recorded_vendors.get(category))
                          for category, label in vendors.items()]
    elif isinstance(vendors, str):
        # A scalar declares one vendor for every category the Audit recorded.
        declared_categories = set(recorded_vendors)
        vendor_results = [_comparable(vendors, label) for label in recorded_vendors.values()]
    if declared_categories:
        # The router prefers a tool-level vendor over its category, so a matching
        # category value does not prove that vendor actually served the tool.
        for tool, label in tool_vendors.items():
            category = next((name for name in declared_categories
                             if tool in TOOLS_CATEGORIES.get(name, {}).get("tools", ())), None)
            if category is None:
                continue
            expected = vendors.get(category) if isinstance(vendors, dict) else vendors
            vendor_results.append(_comparable(expected, label))
    if vendor_results.count(False):
        mismatches.append("vendor")
    if not vendor_results or vendor_results.count(None):
        unverifiable.append("vendor")
    checkpoint = _compare_checkpoint(declared.get("checkpoint_policy"), audited.get("checkpoint_enabled"))
    if checkpoint is None:
        unverifiable.append("checkpoint_policy")
    elif not checkpoint:
        mismatches.append("checkpoint_policy")
    status = "mismatch" if mismatches else "unverifiable" if unverifiable else "matched"
    return status, mismatches, unverifiable


def _read_audit(row, path):
    if path is None or not path.exists():
        return
    row["audit_availability"] = "incomplete"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        return
    if not isinstance(data, dict) or data.get("schema_version") != "1.0":
        return
    run = _section(data, "run")
    identity = ("run_id", "ticker", "trade_date")
    if any(run.get(key) is not None and run[key] != row[key] for key in identity):
        raise ValueError(f"Audit identity mismatch for {row['case_id']}")
    if any(run.get(key) is None for key in identity):
        return
    status, audit_status = run.get("status"), run.get("audit_status")
    row["audit_status"] = audit_status if audit_status in ("complete", "incomplete") else None
    if status == "running":
        row.update(audit_availability="running", run_status=status)
        return
    if status not in _OUTCOMES:
        return
    usage = _section(data, "usage")
    calls, known = _count(usage.get("llm_calls")), _count(usage.get("usage_known_calls"))
    if calls is None or known is None or known > calls:
        known = None
    tokens = _count(usage.get("total_tokens")) if known else None
    usage_status = "unknown" if tokens is None else "complete" if known == calls else "partial"
    if (known and tokens is None) or usage.get("usage_status") not in (None, usage_status):
        known, tokens, usage_status = None, None, "unknown"
    duration = _number(run.get("duration_seconds"))
    rating = _section(data, "result").get("final_rating")
    rating = rating if rating in (*RATINGS_5_TIER, RATING_REVIEW) else None
    if (status == "success" and rating not in RATINGS_5_TIER
            or status == "review_required" and rating != RATING_REVIEW):
        rating = None
    if (audit_status == "complete" and duration is not None and calls is not None
            and known is not None
            and (status in ("failed", "interrupted") or rating is not None)):
        row["audit_availability"] = "complete"
    row.update(
        run_status=status, duration_seconds=duration, llm_calls=calls, usage_known_calls=known,
        total_tokens=tokens, usage_coverage=known / calls if calls and known is not None else None,
        usage_status=usage_status,
        final_rating=rating,
    )
    # Compare whatever configuration the Audit recorded; a missing block stays unverifiable.
    row["config_status"], row["config_mismatches"], row["config_unverifiable"] = _compare_config(
        row["declared_config"], _section(data, "config"),
    )
    row["decision_log_ref"] = data.get("decision_log_ref")
    artifacts = _section(data, "artifacts")
    if artifacts.get("base") == "results_dir" and isinstance(artifacts.get("paths"), list):
        for reference in artifacts["paths"]:
            try:
                row["artifact_paths"].append(_relative(reference))
            except ValueError:
                continue


_DIGEST_RECIPE = "sha256-utf8-v1"


def decision_body(text):
    """The stored body a decision log writes for a decision, as the digest sees it.

    The log writes the escaped text verbatim before its own separator, so the
    trailing newlines it contributes must not change the body's identity.
    """
    return TradingMemoryLog._escape_body_controls(text).rstrip("\n")


def decision_digest(text):
    """Digest of the stored decision body, used to tell one log entry from another.

    A matching digest proves the entry holds the same text, not that this run
    wrote it: a re-run with identical text is dropped by the log's dedup guard.
    """
    return "sha256:" + hashlib.sha256(decision_body(text).encode("utf-8")).hexdigest()


def _entry_bodies(text):
    """Yield each log entry's case key and stored decision body, in file order."""
    for block in text.split(TradingMemoryLog._SEPARATOR):
        stripped = block.strip()
        if not stripped:
            continue
        lines = stripped.splitlines()
        if len(lines) < 2:
            continue
        header = lines[0].strip()
        fields = [field.strip() for field in header[1:-1].split("|")] if (
            header.startswith("[") and header.endswith("]")) else []
        if len(fields) < 2:
            continue
        body = "\n".join(lines[1:])
        match = TradingMemoryLog._DECISION_RE.search(body)
        if match:
            yield (fields[1], fields[0]), fields[2] if len(fields) > 2 else None, match.group(1).rstrip("\n")


def _read_decision_log(path):
    # Constructing a configured TradingMemoryLog can create directories.
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeError):
        raise ValueError("Cannot read decision log") from None


def _decision_entries(text, keys, *, validate_headers=False):
    entries = {}
    for header in TradingMemoryLog.entry_headers(text):
        if not header:
            continue
        fields = []
        if header.startswith("[") and header.endswith("]"):
            fields = [field.strip() for field in header[1:-1].split("|")]
        if validate_headers:
            try:
                if len(fields) < 4 or not all(fields[:4]) or date.fromisoformat(fields[0]).isoformat() != fields[0]:
                    raise ValueError
            except ValueError:
                raise ValueError("Cannot parse decision log entry header") from None
        if len(fields) >= 3 and (key := (fields[1], fields[0])) in keys:
            entries.setdefault(key, []).append(fields[2:])
    return entries


def check_baseline_seed(manifest_path):
    """Reject overlapping decision keys before collecting a batch using its own log."""
    _, inputs, log_path, _ = _load_manifest(manifest_path)
    planned = {(case["ticker"], case["trade_date"]): case["case_id"] for case, _ in inputs}
    text = _read_decision_log(log_path)
    entries = _decision_entries(text, planned.keys(), validate_headers=True)
    conflicts = [
        case_id for (ticker, day), case_id in planned.items()
        if (ticker, day) in entries
    ]
    if conflicts:
        raise ValueError(f"Decision log seed overlaps planned cases: {', '.join(conflicts)}")


def _return_fraction(value):
    if value.endswith("%"):
        try:
            result = float(value[:-1]) / 100
        except ValueError:
            return None
        if math.isfinite(result):
            return result
    return None


def _decision_link(ref, declared_log, log_text, log_root, key, rating):
    """Decide whether this Audit's evidence ties its run to a log entry.

    ``content_match`` means one observed entry satisfies every check at once:
    the case key, the run's rating and the decision body. It does not prove this
    run wrote that entry, because identical text is deduped.
    """
    if not isinstance(ref, dict):
        return "unverifiable", []
    if ref.get("digest_recipe") != _DIGEST_RECIPE:
        return "unverifiable", []
    digest = ref.get("entry_digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        return "unverifiable", []
    wanted = digest[len("sha256:"):]
    reference = ref.get("path")
    if not isinstance(reference, str):
        return "unverifiable", []
    # The reference must name the Decision Log the Manifest declared, using the
    # Audit's results_dir-relative convention; the Manifest directory is that base.
    try:
        resolved = (log_root / _relative(reference)).resolve()
    except ValueError:
        return "unverifiable", []
    if resolved != declared_log:
        return "unverifiable", []
    return ("content_match" if any(_entry_verifies(entry, key, rating, wanted)
                                   for entry in _entry_bodies(log_text))
            else "log_mismatch"), []


def _entry_verifies(entry, key, rating, digest):
    """Whether one log entry is the case's decision: same key, rating and body."""
    entry_key, entry_rating, body = entry
    if entry_key != key or entry_rating != rating:
        return False
    return hashlib.sha256(body.encode("utf-8")).hexdigest() == digest


def _read_settlement(row, entries, holding):
    if row["run_status"] not in ("success", "review_required") or row["final_rating"] is None:
        return
    if row["final_rating"] == RATING_REVIEW:
        row["settlement_status"] = "unscored"
    if row["decision_link"] == "unverifiable":
        # Without verified evidence the log's entries may belong to another run.
        row["decision_status"] = "unverifiable"
        row["settlement_status"] = "unavailable"
        return
    if not entries:
        row["decision_status"] = "missing"
        return
    if len(entries) != 1:
        row["decision_status"] = "ambiguous"
        return
    rating, *outcome = entries[0]
    if rating != row["final_rating"]:
        row["decision_status"] = "rating_mismatch"
        return
    if row["decision_link"] != "content_match":
        # The key and rating agree, but no entry there holds this run's decision.
        row["decision_status"] = "log_mismatch"
        return
    row["decision_status"] = "matched"
    if rating == RATING_REVIEW:
        return
    if outcome == ["pending"]:
        row["settlement_status"] = "pending"
        return
    if len(outcome) >= 3 and outcome[2] == f"{holding}d":
        raw, alpha = map(_return_fraction, outcome[:2])
        if raw is not None and alpha is not None:
            row.update(settlement_status="resolved", alpha=alpha)
            return
    row["decision_status"] = "invalid_outcome"


def _fraction(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def _metrics(rows):
    actual = [row for row in rows if row["run_status"] in _OUTCOMES]
    # Comparable aggregates only include cases whose recorded configuration was proven equal.
    # Terminal outcomes and actual_cases keep counting every real run.
    comparable = [row for row in actual if row["config_status"] == "matched"]
    counts = [row["llm_calls"] for row in comparable if row["llm_calls"] is not None]
    observed = [row for row in comparable if row["usage_known_calls"] is not None]
    observed_calls = sum(counts)
    coverage_known = all(
        row["llm_calls"] is not None
        and (row["llm_calls"] == 0 or row["usage_known_calls"] is not None)
        for row in comparable
    )
    known_calls = sum(row["usage_known_calls"] for row in observed)
    tokens = [row["total_tokens"] for row in comparable if row["total_tokens"] is not None]
    durations = [row["duration_seconds"] for row in comparable if row["duration_seconds"] is not None]
    resolved = [row for row in comparable if row["settlement_status"] == "resolved"]
    directional = [row for row in resolved if row["final_rating"] in _DIRECTIONS]
    hits = sum(row["alpha"] * _DIRECTIONS[row["final_rating"]] > 0 for row in directional)
    outcome_ids = {status: [row["case_id"] for row in actual if row["run_status"] == status]
                   for status in _OUTCOMES}
    return {
        "planned_cases": len(rows), "actual_cases": len(actual),
        "outcomes": {status: {"count": len(ids), "case_ids": ids} for status, ids in outcome_ids.items()},
        "audit_availability": {status: sum(row["audit_availability"] == status for row in rows)
                               for status in ("complete", "incomplete", "running", "missing")},
        "configuration": {status: sum(row["config_status"] == status for row in rows)
                          for status in ("matched", "mismatch", "unverifiable")},
        "configuration_cases": {status: [row["case_id"] for row in rows if row["config_status"] == status]
                                for status in ("matched", "mismatch", "unverifiable")},
        "comparable_cases": len(comparable),
        "llm_calls": sum(counts) if counts else None,
        "total_tokens": sum(tokens) if tokens else None,
        "usage_known_calls": known_calls, "usage_observed_calls": observed_calls,
        "usage_coverage": known_calls / observed_calls if observed_calls and coverage_known else None,
        "usage_unknown_cases": len(comparable) - len(observed),
        "duration_p50_seconds": median(durations) if durations else None,
        "settlement": {status: sum(row["settlement_status"] == status for row in comparable)
                       for status in ("resolved", "pending", "unscored", "unavailable")},
        "directional_coverage": _fraction(len(directional), len(resolved)),
        "directional_hit_rate": _fraction(hits, len(directional)),
        "mean_alpha": mean(row["alpha"] for row in resolved) if resolved else None,
    }


def _load_batch(manifest_path):
    manifest, inputs, log_path, sources = _load_manifest(manifest_path)
    log_text = _read_decision_log(log_path)
    entries = _decision_entries(
        log_text, {(case["ticker"], case["trade_date"]) for case, _ in inputs},
    )
    rows = []
    for case, audit in inputs:
        row = {
            "case_id": case["case_id"], "ticker": case["ticker"], "trade_date": case["trade_date"],
            "run_id": case.get("run_id"), "audit_path": case.get("audit_path"),
            "decision_log": manifest["decision_log"], "artifact_paths": [],
            "audit_availability": "missing", "audit_status": None, "run_status": None,
            "duration_seconds": None, "llm_calls": None, "total_tokens": None,
            "usage_known_calls": None, "usage_coverage": None, "usage_status": "unknown",
            "final_rating": None, "decision_status": "unavailable",
            "settlement_status": "unavailable", "alpha": None,
            "config_status": "unavailable", "config_mismatches": [], "config_unverifiable": [],
            "decision_link": "unverifiable", "declared_config": manifest["config"],
        }
        _read_audit(row, audit)
        # The declaration is only an input to comparison; it is not a per-case fact.
        row.pop("declared_config")
        row["decision_link"], _ = _decision_link(
            row.pop("decision_log_ref", None), log_path, log_text,
            manifest_path.resolve().parent,
            (row["ticker"], row["trade_date"]), row["final_rating"],
        )
        _read_settlement(row, entries.get((row["ticker"], row["trade_date"])),
                         manifest["config"]["holding_period_trading_days"])
        rows.append(row)
    return {"manifest": manifest, "cases": rows, "metrics": _metrics(rows)}, log_path, sources


def _delta(left, right, field):
    if left[field] is None or right[field] is None:
        return None
    return right[field] - left[field]


def _comparability(a, b):
    """Return the reasons a paired case cannot be compared, if any."""
    reasons = []
    for row in (a, b):
        if row["config_status"] != "matched":
            reason = f"configuration_{row['config_status']}"
            if reason not in reasons:
                reasons.append(reason)
    return reasons


def _compare_cases(baseline, candidate):
    left = {row["case_id"]: row for row in baseline["cases"]}
    right = {row["case_id"]: row for row in candidate["cases"]}
    fields = tuple(key for key in baseline["cases"][0] if key != "case_id")
    rows = []
    for case_id in dict.fromkeys((*left, *right)):
        a, b = left.get(case_id), right.get(case_id)
        paired = a is not None and b is not None
        if paired and (a["ticker"], a["trade_date"]) != (b["ticker"], b["trade_date"]):
            raise ValueError(f"Conflicting case identity for {case_id}")
        reasons = _comparability(a, b) if paired else []
        comparable = paired and not reasons
        comparable_ratings = comparable and a["final_rating"] is not None and b["final_rating"] is not None
        rows.append({
            "case_id": case_id, "pair_status": "matched" if paired else "baseline_only" if a else "candidate_only",
            "comparable": comparable,
            "not_comparable_reasons": reasons,
            "duration_delta_seconds": _delta(a, b, "duration_seconds") if comparable else None,
            "llm_calls_delta": _delta(a, b, "llm_calls") if comparable else None,
            "known_tokens_delta": _delta(a, b, "total_tokens") if comparable else None,
            "rating_changed": a["final_rating"] != b["final_rating"] if comparable_ratings else None,
            "alpha_delta": _delta(a, b, "alpha") if comparable else None,
            **{f"baseline_{field}": a[field] if a else None for field in fields},
            **{f"candidate_{field}": b[field] if b else None for field in fields},
        })
    return rows


def _show(value):
    return "N/A" if value is None else str(value)


def _percent(value):
    return "N/A" if value is None else f"{value:.2%}"


def _summary(batch):
    m = batch["metrics"]
    lines = [
        f"## {batch['manifest']['batch_id']}", "",
        f"- Planned cases: {m['planned_cases']}",
        f"- Actual cases: {m['actual_cases']}",
        f"- Observed LLM calls: {_show(m['llm_calls'])}",
        f"- Total known tokens: {_show(m['total_tokens'])}",
        f"- Usage coverage: {_percent(m['usage_coverage'])} "
        f"({m['usage_known_calls']}/{m['usage_observed_calls']} known / observed calls)",
        f"- Cases without coverage data: {m['usage_unknown_cases']}",
        f"- Duration P50 (seconds): {_show(m['duration_p50_seconds'])}",
        f"- Mean alpha: {_percent(m['mean_alpha'])}",
        f"- Comparable cases (config verified): {m['comparable_cases']}",
        "", "### Terminal outcomes", "",
    ]
    for status, outcome in m["outcomes"].items():
        lines.append(f"- {status}: {outcome['count']} ({', '.join(outcome['case_ids']) or 'none'})")
    lines.extend(("", "### Configuration verdicts", ""))
    for status, count in m["configuration"].items():
        ids = m["configuration_cases"][status]
        lines.append(f"- {status}: {count} ({', '.join(ids) or 'none'})")
    for key in ("audit_availability", "settlement"):
        lines.extend(("", f"### {key.replace('_', ' ').title()}", ""))
        lines.extend(f"- {status}: {count}" for status, count in m[key].items())
    lines.extend(("", "### Directional quality", ""))
    for key in ("directional_coverage", "directional_hit_rate"):
        item = m[key]
        lines.append(f"- {key.replace('_', ' ').capitalize()}: {_percent(item['value'])} "
                     f"({item['numerator']}/{item['denominator']})")
    lines.extend(("", "Known token totals include partial observations. Alpha uses the saved log precision."))
    return lines


def _write_outputs(output_dir, manifest, rows, lines, sources):
    root = Path(output_dir).resolve()
    targets = [root / name for name in OUTPUT_NAMES]
    if any(path.resolve() in sources for path in targets):
        raise ValueError("Output would overwrite a source artifact")
    if any(path.exists() and not path.is_file() for path in targets):
        raise ValueError("Baseline output targets must be files")
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                      for key, value in row.items()} for row in rows)
    contents = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
                stream.getvalue(), "\n".join(lines) + "\n")
    root.mkdir(parents=True, exist_ok=True)
    for path, content in zip(targets, contents, strict=True):
        temporary = None
        try:
            with NamedTemporaryFile(dir=root, mode="w", encoding="utf-8", newline="\n", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(content)
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def aggregate_baseline(manifest_path, *, output_dir):
    """Read one frozen batch and write its manifest snapshot, CSV and summary."""
    batch, _, sources = _load_batch(manifest_path)
    _write_outputs(output_dir, batch["manifest"], batch["cases"],
                   ["# Baseline summary", "", *_summary(batch)], sources)
    return batch


def compare_baselines(baseline_manifest, candidate_manifest, *, output_dir):
    """Compare independent batches by case ID in baseline-first planned order."""
    baseline, base_log, base_sources = _load_batch(baseline_manifest)
    candidate, candidate_log, candidate_sources = _load_batch(candidate_manifest)
    if base_log == candidate_log or (base_log.is_file() and candidate_log.is_file()
                                    and base_log.samefile(candidate_log)):
        raise ValueError("Baseline and candidate require separate decision logs")
    if base_sources & candidate_sources:
        raise ValueError("Baseline and candidate require separate artifact bindings")
    rows = _compare_cases(baseline, candidate)
    lines = ["# Baseline comparison", "", "Baseline", "", *_summary(baseline),
             "", "Candidate", "", *_summary(candidate), "", "## Case comparison", "",
             "| Case ID | Pair | Comparable | Not comparable reasons | Baseline status / rating "
             "| Candidate status / rating | Rating changed |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['case_id']} | {row['pair_status']} | {_show(row['comparable'])} | "
                     f"{', '.join(row['not_comparable_reasons']) or '-'} | "
                     f"{_show(row['baseline_run_status'])} / {_show(row['baseline_final_rating'])} | "
                     f"{_show(row['candidate_run_status'])} / {_show(row['candidate_final_rating'])} | "
                     f"{_show(row['rating_changed'])} |")
    _write_outputs(output_dir, {"baseline": baseline["manifest"], "candidate": candidate["manifest"]},
                   rows, lines, base_sources | candidate_sources)
    return {"baseline": baseline, "candidate": candidate, "cases": rows}
