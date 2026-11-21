"""Approved BAS-001 offline cases M3-T01 through M3-T10."""

import csv
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from cli.audit import AuditSession
from cli.main import app
from tradingagents.baseline import aggregate_baseline, check_baseline_seed, compare_baselines
from tradingagents.memory.log import TradingMemoryLog

NAMES = ("baseline_manifest.json", "baseline_cases.csv", "baseline_summary.md")


def _json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _batch(root, count=1):
    return {
        "schema_version": 1,
        "batch_id": root.name,
        "git_commit": "a" * 40,
        "config": {
            "asset_type": "stock", "analysts": ["market", "social", "news", "fundamentals"],
            "research_rounds": 1, "risk_rounds": 1, "holding_period_trading_days": 5,
            "benchmark": "SPY", "provider": "fake", "model": "fixture-model",
            "vendor": "fixture-vendor", "language": "English", "llm_max_retries": 0,
            "llm_timeout_seconds": 180, "checkpoint_policy": "disabled",
            "decision_log_seed": "empty",
        },
        "decision_log": "decisions.md",
        "cases": [
            {"case_id": f"AAPL_2024-03-{i + 10}", "ticker": "AAPL", "trade_date": f"2024-03-{i + 10}",
             "run_id": None, "audit_path": None}
            for i in range(count)
        ],
    }


def _audit_config(**overrides):
    """The Audit config block a run would write for ``_batch()``'s declaration."""
    config = {
        "llm_provider": "fake", "quick_think_llm": "fixture-model", "deep_think_llm": "fixture-model",
        "quick_think_provider": "fake", "deep_think_provider": "fake", "output_language": "English",
        "max_debate_rounds": 1, "max_risk_discuss_rounds": 1, "llm_max_retries": 0,
        "llm_timeout_seconds": 180, "app_retry_max_attempts": 0, "checkpoint_enabled": False,
        "data_vendors": {"core_stock_apis": "fixture-vendor"}, "tool_vendors": {},
        "analysts": ["market", "social", "news", "fundamentals"],
    }
    config.update(overrides)
    return config


def _audit(root, case, *, status="success", rating="Buy", duration=10, calls=2, known=1, tokens=120,
           config=None):
    run_id = f"run-{case['case_id']}"
    case.update(run_id=run_id, audit_path=f"runs/{run_id}/audit/run_audit.json")
    facts = {
        "schema_version": "1.0",
        "run": {"run_id": run_id, "ticker": case["ticker"], "trade_date": case["trade_date"],
                "status": status, "audit_status": "complete", "duration_seconds": duration},
        "config": _audit_config() if config is None else config,
        "usage": {"llm_calls": calls, "total_tokens": tokens, "usage_known_calls": known,
                  "usage_status": "unknown" if not known else "complete" if known == calls else "partial"},
        "result": {"final_rating": rating}, "artifacts": {"base": "results_dir", "paths": []},
    }
    return _json(root / case["audit_path"], facts)


def _log(root, *rows):
    # Same tag format and block separator as TradingMemoryLog.
    root.mkdir(parents=True, exist_ok=True)
    (root / "decisions.md").write_text(
        "".join(f"[{date} | AAPL | {rating} | {outcome}]\n\nDECISION:\nprivate body"
                "\n\n<!-- ENTRY_END -->\n\n" for date, rating, outcome in rows), encoding="utf-8",
    )


def _link_log(root, cases):
    """Give each Audit the evidence a real run writes for its own decision."""
    cases = cases if isinstance(cases, (list, tuple)) else [cases]
    for case in cases:
        path = root / case["audit_path"]
        data = json.loads(path.read_text(encoding="utf-8"))
        data["decision_log_ref"] = _link(root, case, _LOG_BODY)
        _json(path, data)


_LOG_BODY = "private body"


def _run(root, batch, output="out"):
    return aggregate_baseline(_json(root / "manifest.json", batch), output_dir=root / output)


def test_m3_t01_template_freezes_six_cases_without_fabricating_runs(tmp_path):
    template = Path(__file__).resolve().parents[2] / "examples/baseline_manifest.json"
    batch = json.loads(template.read_text(encoding="utf-8"))
    assert [c["case_id"] for c in batch["cases"]] == [
        f"{ticker}_{date}" for ticker in ("AAPL", "GOOGL", "AMZN")
        for date in ("2024-03-15", "2024-09-16")
    ]
    assert all(c["run_id"] is None and c["audit_path"] is None for c in batch["cases"])
    assert batch["config"]["provider"] is None
    assert _run(tmp_path, batch)["metrics"]["planned_cases"] == 6


def test_m3_t02_normal_aggregation_writes_three_artifacts(tmp_path):
    batch = _batch(tmp_path)
    _audit(tmp_path, batch["cases"][0])
    _log(tmp_path, ("2024-03-10", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    _link_log(tmp_path, batch["cases"][0])
    result = _run(tmp_path, batch)
    assert result["metrics"]["actual_cases"] == 1
    assert result["metrics"]["total_tokens"] == 120
    assert result["metrics"]["usage_coverage"] == 0.5
    assert result["cases"][0]["alpha"] == 0.02
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == sorted(NAMES)
    with (tmp_path / "out/baseline_cases.csv").open(encoding="utf-8", newline="") as stream:
        assert list(csv.DictReader(stream))[0]["case_id"] == batch["cases"][0]["case_id"]
    assert "private body" not in "".join((tmp_path / "out" / name).read_text(encoding="utf-8") for name in NAMES)


def test_m3_t03_four_terminal_outcomes_and_duration(tmp_path):
    batch = _batch(tmp_path, 4)
    for i, (status, rating) in enumerate(zip(("success", "review_required", "failed", "interrupted"),
                                             ("Buy", "REVIEW", None, None), strict=True)):
        _audit(tmp_path, batch["cases"][i], status=status, rating=rating, duration=i + 1)
    metrics = _run(tmp_path, batch)["metrics"]
    assert metrics["actual_cases"] == 4
    assert {k: v["count"] for k, v in metrics["outcomes"].items()} == dict.fromkeys(
        ("success", "review_required", "failed", "interrupted"), 1)
    assert metrics["outcomes"]["failed"]["case_ids"] == [batch["cases"][2]["case_id"]]
    assert metrics["duration_p50_seconds"] == 2.5


def test_m3_t04_missing_running_incomplete_and_weighted_usage(tmp_path):
    batch = _batch(tmp_path, 5)
    cases = batch["cases"]
    _audit(tmp_path, cases[1], status="running", duration=999, calls=100, known=100, tokens=999)
    _audit(tmp_path, cases[2], calls=8, known=2, tokens=30)
    path = _audit(tmp_path, cases[3], calls=2, known=2, tokens=10)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["run"]["audit_status"] = "incomplete"
    _json(path, data)
    _audit(tmp_path, cases[4], calls=0, known=0, tokens=None)
    result = _run(tmp_path, batch)
    assert [row["audit_availability"] for row in result["cases"]] == [
        "missing", "running", "complete", "incomplete", "complete"]
    assert result["cases"][0]["run_status"] is None
    assert result["metrics"]["actual_cases"] == 3
    assert result["metrics"]["usage_coverage"] == 0.4
    assert result["metrics"]["total_tokens"] == 40
    empty = _run(tmp_path, _batch(tmp_path), "empty")["metrics"]
    assert empty["usage_coverage"] is None and empty["total_tokens"] is None
    assert empty["llm_calls"] is None
    data["usage"].pop("usage_known_calls")
    _json(path, data)
    incomplete = _run(tmp_path, batch, "missing_counts")["metrics"]
    assert incomplete["usage_observed_calls"] == 10
    assert incomplete["usage_coverage"] is None


def test_usage_coverage_unknown_call_count_in_terminal_audit(tmp_path):
    base, candidate = tmp_path / "base", tmp_path / "candidate"
    batch = _batch(base, 2)
    known, unknown = batch["cases"]
    _audit(base, known, calls=1, known=1)
    run_dir = base / "runs/no-stats"
    unknown.update(run_id="no-stats", audit_path="runs/no-stats/audit/run_audit.json")
    session = AuditSession.begin(
        # A real run records the full configuration; only the statistics handler is absent here.
        run_dir=run_dir, descriptor={**unknown, "analysts": ["market", "social", "news", "fundamentals"]},
        config={**_audit_config(), "results_dir": base}, stats_handler=None,
    )
    audit = session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
    assert audit["run"]["audit_status"] == "complete"
    assert audit["usage"]["llm_calls"] is None

    result = _run(base, batch)
    metrics = result["metrics"]
    assert metrics["actual_cases"] == 2
    assert metrics["outcomes"]["success"]["case_ids"] == [known["case_id"], unknown["case_id"]]
    assert metrics["llm_calls"] == 1 and metrics["total_tokens"] == 120
    assert metrics["usage_coverage"] is None
    assert "- Usage coverage: N/A" in (base / "out/baseline_summary.md").read_text(encoding="utf-8")
    with (base / "out/baseline_cases.csv").open(encoding="utf-8", newline="") as stream:
        known_row, unknown_row = csv.DictReader(stream)
    assert known_row["usage_coverage"] == "1.0"
    assert all(unknown_row[key] == "" for key in ("llm_calls", "total_tokens", "usage_coverage"))

    other = _batch(candidate, 2)
    _audit(candidate, other["cases"][0], calls=1, known=1)
    _audit(candidate, other["cases"][1], calls=0, known=0, tokens=None)
    out = tmp_path / "compare"
    comparison = compare_baselines(
        base / "manifest.json", _json(candidate / "manifest.json", other), output_dir=out,
    )
    assert comparison["baseline"]["metrics"]["usage_coverage"] is None
    assert comparison["candidate"]["metrics"]["usage_coverage"] == 1.0
    assert [
        line for line in (out / "baseline_summary.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("- Usage coverage:")
    ] == [
        "- Usage coverage: N/A (1/1 known / observed calls)",
        "- Usage coverage: 100.00% (1/1 known / observed calls)",
    ]


@pytest.mark.parametrize(
    "calls,known,tokens,coverage",
    [(0, 0, None, None), (1, 1, 120, 1.0), (3, 1, 120, 1 / 3)],
    ids=["known-zero", "full", "partial"],
)
def test_usage_coverage_with_all_call_counts_known(tmp_path, calls, known, tokens, coverage):
    batch = _batch(tmp_path, 2)
    _audit(tmp_path, batch["cases"][0], calls=calls, known=known, tokens=tokens)
    _audit(tmp_path, batch["cases"][1], calls=0, known=0, tokens=None)
    metrics = _run(tmp_path, batch)["metrics"]
    assert metrics["actual_cases"] == 2
    assert metrics["llm_calls"] == calls
    assert metrics["total_tokens"] == tokens
    assert metrics["usage_coverage"] == coverage


def test_m3_t05_settlement_ignores_seed_and_disputed_rows(tmp_path):
    batch = _batch(tmp_path, 6)
    for i, rating in enumerate(("Buy", "Hold", "REVIEW", "Buy", "Buy", "Buy")):
        _audit(tmp_path, batch["cases"][i], rating=rating,
               status="review_required" if rating == "REVIEW" else "success")
    _log(tmp_path, ("2023-01-01", "Buy", "+99% | +99% | 5d"),
         ("2024-03-10", "Buy", "+3% | +2% | 5d"),
         ("2024-03-11", "Hold", "pending"),
         ("2024-03-12", "REVIEW", "pending"),
         ("2024-03-13", "Sell", "+3% | +2% | 5d"),
         ("2024-03-14", "Buy", "pending"), ("2024-03-14", "Buy", "+3% | +2% | 5d"),
         ("2024-03-15", "Buy", "pending | +2% | 5d"))
    _link_log(tmp_path, batch["cases"])
    result = _run(tmp_path, batch)
    assert [row["settlement_status"] for row in result["cases"]] == [
        "resolved", "pending", "unscored", "unavailable", "unavailable", "unavailable"]
    assert result["cases"][3]["decision_status"] == "rating_mismatch"
    assert result["cases"][4]["decision_status"] == "ambiguous"
    assert result["cases"][5]["decision_status"] == "invalid_outcome"
    assert result["metrics"]["mean_alpha"] == 0.02


def test_m3_t06_directional_quality_includes_hold_only_where_applicable(tmp_path):
    batch = _batch(tmp_path, 5)
    for case, rating in zip(batch["cases"], ("Buy", "Sell", "Overweight", "Underweight", "Hold"), strict=True):
        _audit(tmp_path, case, rating=rating)
    _log(tmp_path, ("2024-03-10", "Buy", "+3% | +2% | 5d"),
         ("2024-03-11", "Sell", "-2% | -1% | 5d"),
         ("2024-03-12", "Overweight", "+0% | +0% | 5d"),
         ("2024-03-13", "Underweight", "+2% | +1% | 5d"),
         ("2024-03-14", "Hold", "+3% | +3% | 5d"))
    _link_log(tmp_path, batch["cases"])
    m = _run(tmp_path, batch)["metrics"]
    assert m["directional_coverage"] == {"numerator": 4, "denominator": 5, "value": 0.8}
    assert m["directional_hit_rate"] == {"numerator": 2, "denominator": 4, "value": 0.5}
    assert m["mean_alpha"] == pytest.approx(0.01)


def test_m3_t07_compare_by_id_and_preserve_unmatched_cases(tmp_path):
    base, candidate = tmp_path / "base", tmp_path / "candidate"
    a, b = _batch(base, 2), _batch(candidate, 3)
    b["cases"].pop(1)
    _audit(base, a["cases"][0], rating="Buy", duration=1)
    _audit(candidate, b["cases"][0], rating="Hold", duration=3)
    b["cases"].reverse()
    p, q = _json(base / "manifest.json", a), _json(candidate / "manifest.json", b)
    result = compare_baselines(p, q, output_dir=tmp_path / "compare")
    rows = result["cases"]
    assert [row["pair_status"] for row in rows] == ["matched", "baseline_only", "candidate_only"]
    assert rows[0]["duration_delta_seconds"] == 2 and rows[0]["rating_changed"] is True
    assert rows[1]["rating_changed"] is None
    assert all((tmp_path / "compare" / name).is_file() for name in NAMES)


def test_m3_t08_same_inputs_produce_identical_bytes(tmp_path):
    batch = _batch(tmp_path)
    _audit(tmp_path, batch["cases"][0])
    _run(tmp_path, batch, "first")
    _run(tmp_path, batch, "second")
    for name in NAMES:
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes()


def test_m3_t09_reject_unsafe_paths_and_preserve_inputs(tmp_path):
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    path = _audit(tmp_path, case)
    original = path.read_bytes()
    with patch("socket.socket.connect", side_effect=AssertionError("network is forbidden")):
        _run(tmp_path, batch)
    assert path.read_bytes() == original
    source_manifest = _json(tmp_path / NAMES[0], batch)
    manifest_bytes = source_manifest.read_bytes()
    with pytest.raises(ValueError, match="overwrite"):
        aggregate_baseline(source_manifest, output_dir=tmp_path)
    assert source_manifest.read_bytes() == manifest_bytes
    batch["decision_log"] = "absent/sub/decisions.md"
    _run(tmp_path, batch)
    assert not (tmp_path / "absent").exists()
    case["audit_path"] = "../outside.json"
    with pytest.raises(ValueError, match="path"):
        _run(tmp_path, batch)
    case["audit_path"] = path.relative_to(tmp_path).as_posix()
    case["run_id"] = "wrong-run"
    with pytest.raises(ValueError, match="identity"):
        _run(tmp_path, batch)
    batch["cases"].append(dict(case))
    with pytest.raises(ValueError, match="Duplicate case_id"):
        _run(tmp_path, batch)


def test_m3_t10_cli_aggregate_compare_and_errors(tmp_path):
    root, other = tmp_path / "base", tmp_path / "candidate"
    a, b = _batch(root), _batch(other)
    _audit(root, a["cases"][0], status="failed", rating=None)
    p, q = _json(root / "manifest.json", a), _json(other / "manifest.json", b)
    runner = CliRunner()
    assert runner.invoke(app, ["baseline", str(p)]).exit_code == 0
    result = runner.invoke(app, ["baseline", str(p), "--candidate", str(q), "--output-dir", str(tmp_path / "out")])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out/baseline_summary.md").is_file()
    p.write_text("not JSON", encoding="utf-8")
    assert runner.invoke(app, ["baseline", str(p)]).exit_code == 1


def test_seed_preflight_rejects_existing_settlement(tmp_path):
    batch = _batch(tmp_path, 2)
    case = batch["cases"][1]
    manifest = _json(tmp_path / "manifest.json", batch)
    log_path = tmp_path / batch["decision_log"]
    log = TradingMemoryLog({"memory_log_path": log_path})
    ticker, day = case["ticker"], case["trade_date"]
    log.store_decision(ticker, day, "Rating: Buy\nOld decision")
    assert log.update_with_outcome(ticker, day, 0.03, 0.02, 5, "Old reflection", "2024-03-18")
    original = log_path.read_bytes()

    log.store_decision(ticker, day, "Rating: Buy\nNew decision")
    assert log_path.read_bytes() == original
    entry, = log.load_entries()
    assert entry["alpha"] == "+2.0%" and not entry["pending"]

    with pytest.raises(ValueError, match=case["case_id"]):
        check_baseline_seed(manifest)
    assert log_path.read_bytes() == original


@pytest.mark.parametrize("seed", ["non-overlap", "empty", "missing"])
def test_seed_preflight_accepts_clean_input_without_writing(tmp_path, seed):
    batch = _batch(tmp_path)
    batch["decision_log"] = "seed/decisions.md"
    manifest = _json(tmp_path / "manifest.json", batch)
    log_path = tmp_path / batch["decision_log"]
    if seed == "non-overlap":
        log = TradingMemoryLog({"memory_log_path": log_path})
        log.store_decision("AAPL", "2024-03-09", "Rating: Buy")
        log.store_decision("MSFT", "2024-03-10", "Rating: Buy")
    elif seed == "empty":
        log_path.parent.mkdir()
        log_path.touch()
    before = {file.relative_to(tmp_path): file.read_bytes() for file in tmp_path.rglob("*") if file.is_file()}
    check_baseline_seed(manifest)
    assert {file.relative_to(tmp_path): file.read_bytes()
            for file in tmp_path.rglob("*") if file.is_file()} == before
    if seed == "missing":
        assert not log_path.parent.exists()


@pytest.mark.parametrize("content", [b"not a decision log", b"\xff"], ids=["malformed", "invalid-utf8"])
def test_seed_preflight_rejects_unparseable_log(tmp_path, content):
    batch = _batch(tmp_path)
    manifest = _json(tmp_path / "manifest.json", batch)
    log_path = tmp_path / batch["decision_log"]
    log_path.write_bytes(content)
    with pytest.raises(ValueError, match="decision log"):
        check_baseline_seed(manifest)
    assert log_path.read_bytes() == content


def test_seed_preflight_catches_real_entry_after_a_quoted_tag(tmp_path):
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    manifest = _json(tmp_path / "manifest.json", batch)
    log_path = tmp_path / batch["decision_log"]
    log = TradingMemoryLog({"memory_log_path": log_path})
    log.store_decision("MSFT", case["trade_date"],
                       f"Rating: Buy\n[{case['trade_date']} | {case['ticker']} | Buy | pending]")
    log.store_decision(case["ticker"], case["trade_date"], "Rating: Sell")
    assert len(log.load_entries()) == 2
    with pytest.raises(ValueError, match=case["case_id"]):
        check_baseline_seed(manifest)


def test_seed_preflight_cli_exits_without_generating_reports(tmp_path):
    batch = _batch(tmp_path)
    manifest = _json(tmp_path / "manifest.json", batch)
    args = ["baseline", str(manifest), "--check-seed"]
    runner = CliRunner()
    log_path = tmp_path / batch["decision_log"]
    assert runner.invoke(app, args).exit_code == 0
    assert not log_path.exists()

    case = batch["cases"][0]
    TradingMemoryLog({"memory_log_path": log_path}).store_decision(
        case["ticker"], case["trade_date"], "Rating: Buy",
    )
    before = log_path.read_bytes()
    result = runner.invoke(app, args)
    assert result.exit_code == 1 and case["case_id"] in result.output
    assert log_path.read_bytes() == before
    assert not (tmp_path / "baseline_output").exists()
    assert not (tmp_path / "baseline_comparison").exists()


# --- BAS-001 configuration consistency (P1-A) -------------------------------
# A case whose Audit reports a different configuration from the Manifest stays
# visible, keeps its measured facts, but leaves the comparable experiment
# aggregates (P50, usage totals, decision quality) and paired deltas.

def test_baseline_config_mismatch_keeps_case_but_excludes_comparable_metrics(tmp_path):
    batch = _batch(tmp_path)
    # The decision log settles this case, so Alpha can only disappear via the config filter.
    _log(tmp_path, ("2024-03-10", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        max_debate_rounds=2, llm_timeout_seconds=75, quick_think_llm="other-model",
    ))
    _link_log(tmp_path, batch["cases"][0])
    result = _run(tmp_path, batch)
    row, metrics = result["cases"][0], result["metrics"]
    # The case really ran: outcome, measured facts and settlement stay visible.
    assert row["run_status"] == "success" and row["audit_availability"] == "complete"
    assert metrics["actual_cases"] == 1
    assert metrics["outcomes"]["success"]["case_ids"] == [batch["cases"][0]["case_id"]]
    assert row["duration_seconds"] == 10 and row["llm_calls"] == 2 and row["final_rating"] == "Buy"
    assert row["decision_status"] == "matched" and row["settlement_status"] == "resolved"
    assert row["alpha"] == 0.02
    # Comparable aggregates exclude it.
    assert row["config_status"] == "mismatch"
    assert "research_rounds" in row["config_mismatches"]
    assert "llm_timeout_seconds" in row["config_mismatches"]
    assert "model" in row["config_mismatches"]
    assert metrics["duration_p50_seconds"] is None
    assert metrics["llm_calls"] is None and metrics["total_tokens"] is None
    assert metrics["usage_coverage"] is None
    assert metrics["mean_alpha"] is None
    assert metrics["directional_coverage"] == {"numerator": 0, "denominator": 0, "value": None}
    assert metrics["directional_hit_rate"] == {"numerator": 0, "denominator": 0, "value": None}
    assert metrics["configuration"] == {"matched": 0, "mismatch": 1, "unverifiable": 0}
    summary = (tmp_path / "out/baseline_summary.md").read_text(encoding="utf-8")
    assert "### Configuration verdicts" in summary
    assert "mismatch: 1 (AAPL_2024-03-10)" in summary


def test_baseline_matching_config_is_counted_normally(tmp_path):
    batch = _batch(tmp_path)
    _audit(tmp_path, batch["cases"][0], config=_audit_config())
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "matched"
    assert row["config_mismatches"] == []


def test_baseline_unverifiable_config_is_excluded_from_comparables(tmp_path):
    batch = _batch(tmp_path, 2)
    _audit(tmp_path, batch["cases"][0])
    data = json.loads(_audit(tmp_path, batch["cases"][1]).read_text(encoding="utf-8"))
    data.pop("config")
    _json(tmp_path / batch["cases"][1]["audit_path"], data)
    result = _run(tmp_path, batch)
    matched, unverifiable = result["cases"]
    assert matched["config_status"] == "matched"
    assert unverifiable["config_status"] == "unverifiable"
    metrics = result["metrics"]
    assert metrics["actual_cases"] == 2
    assert metrics["configuration"] == {"matched": 1, "mismatch": 0, "unverifiable": 1}
    assert metrics["llm_calls"] == 2 and metrics["duration_p50_seconds"] == 10


def test_baseline_unverifiable_field_is_not_a_mismatch(tmp_path):
    # A field the Audit reports as "not_available" cannot be proven equal or different.
    batch = _batch(tmp_path)
    _audit(tmp_path, batch["cases"][0], config=_audit_config(llm_timeout_seconds="not_available"))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "unverifiable"
    assert "llm_timeout_seconds" in row["config_unverifiable"]
    assert row["config_mismatches"] == []


def test_baseline_checkpoint_policy_semantics(tmp_path):
    batch = _batch(tmp_path)
    # Declared "disabled" but the Audit says checkpointing was on: a confirmed conflict.
    _audit(tmp_path, batch["cases"][0], config=_audit_config(checkpoint_enabled=True))
    assert _run(tmp_path, batch)["cases"][0]["config_status"] == "mismatch"

    # "fresh-namespace" plus enabled=true cannot prove a fresh namespace was used.
    batch["config"]["checkpoint_policy"] = "fresh-namespace"
    _audit(tmp_path, batch["cases"][0], config=_audit_config(checkpoint_enabled=True))
    assert _run(tmp_path, batch, "fresh")["cases"][0]["config_status"] == "unverifiable"

    # "fresh-namespace" plus enabled=false contradicts the declaration.
    batch["config"]["checkpoint_policy"] = "fresh-namespace"
    _audit(tmp_path, batch["cases"][0], config=_audit_config(checkpoint_enabled=False))
    assert _run(tmp_path, batch, "off")["cases"][0]["config_status"] == "mismatch"


@pytest.mark.parametrize("field,tier,declared,overrides", [
    ("provider", None, "fake", {"quick_think_provider": "other"}),
    ("provider", None, "fake", {"deep_think_provider": "other"}),
    ("provider", "quick", {"quick": "fake", "deep": "fake"}, {"quick_think_provider": "other"}),
    ("provider", "deep", {"quick": "fake", "deep": "fake"}, {"deep_think_provider": "other"}),
    ("model", None, "fixture-model", {"quick_think_llm": "other"}),
    ("model", None, "fixture-model", {"deep_think_llm": "other"}),
    ("model", "quick", {"quick": "fixture-model", "deep": "fixture-model"}, {"quick_think_llm": "other"}),
    ("model", "deep", {"quick": "fixture-model", "deep": "fixture-model"}, {"deep_think_llm": "other"}),
], ids=[
    "provider-scalar-quick", "provider-scalar-deep", "provider-quick", "provider-deep",
    "model-scalar-quick", "model-scalar-deep", "model-quick", "model-deep",
])
def test_baseline_provider_and_model_single_and_tier_formats(tmp_path, field, tier, declared, overrides):
    batch = _batch(tmp_path)
    batch["config"][field] = declared
    _audit(tmp_path, batch["cases"][0], config=_audit_config(**overrides))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "mismatch" and field in row["config_mismatches"]


def test_baseline_vendor_compares_only_corresponding_fields(tmp_path):
    batch = _batch(tmp_path)
    batch["config"]["vendor"] = {"core_stock_apis": "fixture-vendor"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        data_vendors={"core_stock_apis": "other-vendor", "news_data": "unrelated"},
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "mismatch" and row["config_mismatches"] == ["vendor"]

    batch["config"]["vendor"] = {"news_data": "unknown-vendor"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(data_vendors={}))
    assert _run(tmp_path, batch, "absent")["cases"][0]["config_status"] == "unverifiable"


def test_baseline_vendor_ignores_undeclared_categories(tmp_path):
    # Only declared categories are compared; an extra Audit category is not a conflict.
    batch = _batch(tmp_path)
    batch["config"]["vendor"] = {"core_stock_apis": "fixture-vendor"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        data_vendors={"core_stock_apis": "fixture-vendor", "news_data": "unrelated"},
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "matched"
    assert row["config_mismatches"] == [] and row["config_unverifiable"] == []


def test_baseline_tool_vendor_override_is_a_mismatch(tmp_path):
    # Tool-level config wins over the category in the router, so a matching
    # category value alone does not prove the category vendor was used.
    batch = _batch(tmp_path)
    batch["config"]["vendor"] = {"core_stock_apis": "yfinance"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        data_vendors={"core_stock_apis": "yfinance"},
        tool_vendors={"get_stock_data": "alpha_vantage"},
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "mismatch" and row["config_mismatches"] == ["vendor"]


def test_baseline_tool_vendor_override_on_unrelated_category_is_ignored(tmp_path):
    # An override on a tool outside the declared categories does not conflict.
    batch = _batch(tmp_path)
    batch["config"]["vendor"] = {"core_stock_apis": "yfinance"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        data_vendors={"core_stock_apis": "yfinance"},
        tool_vendors={"get_news": "alpha_vantage"},
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "matched" and row["config_mismatches"] == []


def test_baseline_tool_vendor_equal_to_declaration_stays_matched(tmp_path):
    # Repeating the declared vendor at tool level changes nothing.
    batch = _batch(tmp_path)
    batch["config"]["vendor"] = {"core_stock_apis": "yfinance"}
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        data_vendors={"core_stock_apis": "yfinance"},
        tool_vendors={"get_stock_data": "yfinance"},
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "matched" and row["config_mismatches"] == []


def test_baseline_app_retry_attempts_is_checked_when_declared(tmp_path):
    batch = _batch(tmp_path)
    batch["config"]["app_retry_max_attempts"] = 0
    _audit(tmp_path, batch["cases"][0], config=_audit_config(app_retry_max_attempts=2))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "mismatch" and row["config_mismatches"] == ["app_retry_max_attempts"]

    batch["config"]["app_retry_max_attempts"] = 0
    _audit(tmp_path, batch["cases"][0], config=_audit_config(app_retry_max_attempts=0))
    assert _run(tmp_path, batch, "ok")["cases"][0]["config_status"] == "matched"


def test_baseline_absent_app_retry_attempts_stays_compatible(tmp_path):
    # Older Manifests omit the optional field; it must not become a conflict.
    batch = _batch(tmp_path)
    assert "app_retry_max_attempts" not in batch["config"]
    _audit(tmp_path, batch["cases"][0], config=_audit_config(app_retry_max_attempts=2))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "matched" and row["config_mismatches"] == []


def test_baseline_confirmed_conflicts_survive_unverifiable_fields(tmp_path):
    # One unverifiable field must not hide a conflict confirmed by another field.
    batch = _batch(tmp_path)
    _audit(tmp_path, batch["cases"][0], config=_audit_config(
        llm_timeout_seconds=75, quick_think_llm="not_available",
    ))
    row = _run(tmp_path, batch)["cases"][0]
    assert row["config_status"] == "mismatch"
    assert row["config_mismatches"] == ["llm_timeout_seconds"]
    assert "model" in row["config_unverifiable"]


def test_baseline_comparison_flags_config_mismatch_without_deltas(tmp_path):
    base, candidate = tmp_path / "base", tmp_path / "candidate"
    a, b = _batch(base), _batch(candidate)
    # Both batches settle the same case, so Alpha deltas would appear without the config filter.
    _log(base, ("2024-03-10", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    _log(candidate, ("2024-03-10", "Sell", "+1.0% | -1.5% | 5d | resolved:2024-03-18"))
    _audit(base, a["cases"][0], rating="Buy", duration=10, calls=2, tokens=120)
    _audit(candidate, b["cases"][0], rating="Sell", duration=30, calls=9, tokens=900,
           config=_audit_config(max_debate_rounds=2, llm_timeout_seconds=75))
    _link_log(base, a["cases"][0])
    _link_log(candidate, b["cases"][0])
    result = compare_baselines(
        _json(base / "manifest.json", a), _json(candidate / "manifest.json", b),
        output_dir=tmp_path / "compare",
    )
    baseline_row, candidate_row = result["baseline"]["cases"][0], result["candidate"]["cases"][0]
    assert baseline_row["alpha"] == 0.02 and candidate_row["alpha"] == -0.015
    row = result["cases"][0]
    # The pair is kept and still paired by case_id, but is not comparable.
    assert row["pair_status"] == "matched"
    assert row["comparable"] is False
    assert "configuration_mismatch" in row["not_comparable_reasons"]
    assert row["rating_changed"] is None
    assert all(row[key] is None for key in (
        "duration_delta_seconds", "llm_calls_delta", "known_tokens_delta", "alpha_delta"))
    assert row["baseline_final_rating"] == "Buy" and row["candidate_final_rating"] == "Sell"
    assert row["baseline_alpha"] == 0.02 and row["candidate_alpha"] == -0.015
    report = (tmp_path / "compare/baseline_summary.md").read_text(encoding="utf-8")
    assert "configuration_mismatch" in report


def test_baseline_comparison_comparable_pair_keeps_deltas(tmp_path):
    base, candidate = tmp_path / "base", tmp_path / "candidate"
    a, b = _batch(base), _batch(candidate)
    # Same settled case in both batches: a comparable pair must still show the Alpha delta.
    _log(base, ("2024-03-10", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    _log(candidate, ("2024-03-10", "Sell", "+1.0% | +0.5% | 5d | resolved:2024-03-18"))
    _audit(base, a["cases"][0], rating="Buy", duration=10)
    _audit(candidate, b["cases"][0], rating="Sell", duration=30)
    _link_log(base, a["cases"][0])
    _link_log(candidate, b["cases"][0])
    row = compare_baselines(
        _json(base / "manifest.json", a), _json(candidate / "manifest.json", b),
        output_dir=tmp_path / "compare",
    )["cases"][0]
    assert row["comparable"] is True and row["not_comparable_reasons"] == []
    assert row["duration_delta_seconds"] == 20 and row["rating_changed"] is True
    assert row["alpha_delta"] == pytest.approx(-0.015)


# --- BAS-001 decision-log linkage (P1-B) ------------------------------------
# A re-run writes a new Audit but the log keeps the first entry for the same
# (trade_date, ticker). The Audit records a digest of the decision it wrote so
# aggregation can tell "this log entry is my decision" from "someone else's".

def _write_run_log(root, rows):
    """Write a decision log the way a real run does: through TradingMemoryLog."""
    log = TradingMemoryLog({"memory_log_path": root / "decisions.md"})
    for day, ticker, decision in rows:
        log.store_decision(ticker, day, decision)
    return root / "decisions.md"


def _settle_log(root, ticker, day, outcome):
    """Replace the pending tag with a settled one, as the settling pass does."""
    path = root / "decisions.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace(f"[{day} | {ticker} | Buy | pending]",
                        f"[{day} | {ticker} | Buy | {outcome}]")
    path.write_text(text, encoding="utf-8")
    return path


def _body_digest(decision):
    """Independent reference digest: same recipe, computed the test's own way.

    This deliberately does not import the production helper, so a bug in the
    implementation cannot make both sides agree by construction. It models the
    log's real storage: the separator owns the trailing newlines, so they are
    not part of the body's identity.
    """
    import hashlib

    escaped = decision.replace("<!-- ENTRY_END -->", "&lt;!-- ENTRY_END --&gt;")
    escaped = re.sub(r"(^|[\r\n])(DECISION|REFLECTION):", r"\1\2&#58;", escaped)
    stored = escaped.rstrip("\n") or escaped
    return "sha256:" + hashlib.sha256(stored.encode("utf-8")).hexdigest()


def _link(root, case, decision, *, path="decisions.md", extra=None):
    """Attach the Audit evidence a linked run writes for its own decision."""
    ref = {"path": path, "entry_digest": _body_digest(decision), "digest_recipe": "sha256-utf8-v1"}
    ref.update(extra or {})
    return ref


def test_audit_omits_evidence_when_the_log_kept_another_entry(tmp_path):
    # A deduped re-run must not claim the settled entry it did not write.
    base = tmp_path / "run"
    log = TradingMemoryLog({"memory_log_path": base / "decisions.md"})
    log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nFirst thesis.")
    log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nSecond thesis.")
    session = AuditSession.begin(
        run_dir=base / "runs/r2",
        descriptor={"run_id": "r2", "ticker": "AAPL", "trade_date": "2024-03-10"},
        config={**_audit_config(), "results_dir": base, "memory_log_path": base / "decisions.md"},
        stats_handler=None,
    )
    session.finish(status="success",
                   final_state={"final_trade_decision": "**Rating**: Buy\n\nSecond thesis."})
    written = json.loads((base / "runs/r2/audit/run_audit.json").read_text(encoding="utf-8"))
    assert "decision_log_ref" not in written


def test_audit_records_the_digest_of_the_decision_it_wrote(tmp_path):
    # The evidence has to come from the real Audit writer, read back from disk.
    base = tmp_path / "run"
    decision = "**Rating**: Buy\n\nBuy AAPL on momentum."
    _write_run_log(base, [("2024-03-10", "AAPL", decision)])
    session = AuditSession.begin(
        run_dir=base / "runs/r1",
        descriptor={"run_id": "r1", "ticker": "AAPL", "trade_date": "2024-03-10"},
        config={**_audit_config(), "results_dir": base, "memory_log_path": base / "decisions.md"},
        stats_handler=None,
    )
    session.finish(status="success", final_state={"final_trade_decision": decision})
    written = json.loads((base / "runs/r1/audit/run_audit.json").read_text(encoding="utf-8"))
    ref = written["decision_log_ref"]
    assert ref["entry_digest"] == _body_digest(decision)
    assert ref["digest_recipe"] == "sha256-utf8-v1"
    assert ref["path"] == "decisions.md"


def test_same_rating_different_body_rejects_the_stale_alpha(tmp_path):
    # Run 1 wrote Buy and the log settled it; run 2 wrote a different Buy that
    # the dedup guard dropped. Run 2 must not inherit run 1's settlement.
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    log = TradingMemoryLog({"memory_log_path": tmp_path / "decisions.md"})
    log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nFirst thesis.")
    _settle_log(tmp_path, "AAPL", "2024-03-10", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    # Run 2: same rating, different body. The dedup guard drops it.
    log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nSecond thesis.")
    entries = log.load_entries()
    assert len(entries) == 1
    assert entries[0]["decision"] == "**Rating**: Buy\n\nFirst thesis."

    _audit(tmp_path, case, config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, "**Rating**: Buy\n\nSecond thesis.")
    _json(tmp_path / case["audit_path"], data)

    result = _run(tmp_path, batch)
    row, metrics = result["cases"][0], result["metrics"]
    assert row["decision_link"] == "log_mismatch"
    assert row["settlement_status"] == "unavailable" and row["alpha"] is None
    assert metrics["mean_alpha"] is None


def test_stale_settlement_is_excluded_from_paired_alpha_delta(tmp_path):
    base, candidate = tmp_path / "base", tmp_path / "candidate"
    a, b = _batch(base), _batch(candidate)
    # Baseline side: a valid, verified settlement, so its Alpha must be present.
    base_decision = "**Rating**: Buy\n\nBaseline thesis."
    _write_run_log(base, [("2024-03-10", "AAPL", base_decision)])
    _settle_log(base, "AAPL", "2024-03-10", "+3.0% | +0.5% | 5d | resolved:2024-03-18")
    # Candidate side: run 1 settled, run 2 wrote a different body and was dropped.
    cand_log = TradingMemoryLog({"memory_log_path": candidate / "decisions.md"})
    (candidate / "decisions.md").parent.mkdir(parents=True, exist_ok=True)
    cand_log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nOld thesis.")
    _settle_log(candidate, "AAPL", "2024-03-10", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    cand_log.store_decision("AAPL", "2024-03-10", "**Rating**: Buy\n\nNew thesis.")
    assert len(cand_log.load_entries()) == 1

    _audit(base, a["cases"][0], rating="Buy")
    _audit(candidate, b["cases"][0], rating="Buy", config=_audit_config())
    for root, batch_case, decision in (
        (base, a["cases"][0], base_decision), (candidate, b["cases"][0], "**Rating**: Buy\n\nNew thesis."),
    ):
        data = json.loads((root / batch_case["audit_path"]).read_text(encoding="utf-8"))
        data["decision_log_ref"] = _link(root, batch_case, decision)
        _json(root / batch_case["audit_path"], data)

    result = compare_baselines(
        _json(base / "manifest.json", a), _json(candidate / "manifest.json", b),
        output_dir=tmp_path / "compare",
    )
    row = result["cases"][0]
    assert result["baseline"]["cases"][0]["alpha"] == 0.005
    assert result["candidate"]["cases"][0]["alpha"] is None
    assert result["candidate"]["cases"][0]["decision_link"] == "log_mismatch"
    assert row["alpha_delta"] is None
    # The pair itself is otherwise comparable.
    assert row["comparable"] is True


def test_digest_still_verifies_after_reflection_is_appended(tmp_path):
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    decision = "**Rating**: Buy\n\nHold through earnings."
    path = _write_run_log(tmp_path, [("2024-03-10", "AAPL", decision)])
    TradingMemoryLog({"memory_log_path": path}).update_with_outcome(
        "AAPL", "2024-03-10", raw_return=0.03, alpha_return=0.02, holding_days=5,
        reflection="The thesis held.", resolution_date="2024-03-18",
    )
    _audit(tmp_path, case, config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, decision)
    _json(tmp_path / case["audit_path"], data)

    row = _run(tmp_path, batch)["cases"][0]
    assert "REFLECTION:" in path.read_text(encoding="utf-8")
    assert row["decision_link"] == "content_match"
    assert row["settlement_status"] == "resolved" and row["alpha"] == 0.02


def test_digest_covers_escaped_body_markers(tmp_path):
    # A decision containing the log's own markers is escaped on write; the
    # digest must cover that escaped body, not the raw text.
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    decision = "**Rating**: Buy\n\n<!-- ENTRY_END -->\nDECISION: quoted marker\nHold."
    _write_run_log(tmp_path, [("2024-03-10", "AAPL", decision)])
    _settle_log(tmp_path, "AAPL", "2024-03-10", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    _audit(tmp_path, case, config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, decision)
    _json(tmp_path / case["audit_path"], data)

    row = _run(tmp_path, batch)["cases"][0]
    assert row["decision_link"] == "content_match"
    assert row["alpha"] == 0.02


def test_digest_tolerates_trailing_newline_in_the_decision(tmp_path):
    # A decision that ends with a newline is stored with it; the digest and the
    # log reader must agree on the same body so a legitimate Alpha is not lost.
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    decision = "**Rating**: Buy\n\nBuy AAPL on momentum.\n"
    _write_run_log(tmp_path, [("2024-03-10", "AAPL", decision)])
    _settle_log(tmp_path, "AAPL", "2024-03-10", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    _audit(tmp_path, case, config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, decision)
    _json(tmp_path / case["audit_path"], data)

    # The Audit's digest must agree with the log the run wrote, newline included.
    from tradingagents.baseline import decision_digest

    assert decision_digest(decision).endswith(_body_digest(decision)[len("sha256:"):])

    result = _run(tmp_path, batch)
    row = result["cases"][0]
    assert row["decision_link"] == "content_match"
    assert row["settlement_status"] == "resolved" and row["alpha"] == 0.02
    assert result["metrics"]["mean_alpha"] == 0.02


def test_missing_or_unsupported_evidence_is_unverifiable(tmp_path):
    batch = _batch(tmp_path, 3)
    cases = batch["cases"]
    _log(tmp_path, ("2024-03-10", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"),
         ("2024-03-11", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"),
         ("2024-03-12", "Buy", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    for case in cases:
        _audit(tmp_path, case, config=_audit_config())

    # No evidence at all (an Audit written before the field existed).
    # Unsupported recipe: cannot be trusted to mean the same digest.
    data = json.loads((tmp_path / cases[1]["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, cases[1], "**Rating**: Buy\n\nBody.", extra={"digest_recipe": "md5-v0"})
    _json(tmp_path / cases[1]["audit_path"], data)
    # Reference to a different, declared-elsewhere decision log.
    data = json.loads((tmp_path / cases[2]["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, cases[2], "**Rating**: Buy\n\nBody.", path="other.md")
    _json(tmp_path / cases[2]["audit_path"], data)

    result = _run(tmp_path, batch)
    assert [row["decision_link"] for row in result["cases"]] == [
        "unverifiable", "unverifiable", "unverifiable"]
    # Scheme A: no Alpha, but every real run and its measurements stay.
    assert all(row["alpha"] is None for row in result["cases"])
    assert result["metrics"]["mean_alpha"] is None
    assert result["metrics"]["actual_cases"] == 3
    assert result["metrics"]["llm_calls"] == 6 and result["metrics"]["duration_p50_seconds"] == 10


def test_link_failure_keeps_p1a_statistics_intact(tmp_path):
    # A linkage failure is not a configuration problem: P1-A still aggregates
    # duration and usage for a matched-configuration case.
    batch = _batch(tmp_path, 2)
    linked, unlinked = batch["cases"]
    _write_run_log(tmp_path, [("2024-03-10", "AAPL", "**Rating**: Buy\n\nOld thesis.")])
    _settle_log(tmp_path, "AAPL", "2024-03-10", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    _audit(tmp_path, linked, config=_audit_config(), duration=4, calls=3, known=3, tokens=90)
    data = json.loads((tmp_path / linked["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, linked, "**Rating**: Buy\n\nNew thesis.")
    _json(tmp_path / linked["audit_path"], data)
    _audit(tmp_path, unlinked, config=_audit_config(), duration=8, calls=1, known=1, tokens=30)

    result = _run(tmp_path, batch)
    first, second = result["cases"]
    metrics = result["metrics"]
    assert first["config_status"] == "matched" and first["decision_link"] == "log_mismatch"
    assert first["run_status"] == "success" and second["decision_link"] == "unverifiable"
    assert metrics["actual_cases"] == 2
    assert metrics["comparable_cases"] == 2
    assert metrics["llm_calls"] == 4 and metrics["total_tokens"] == 120
    assert metrics["duration_p50_seconds"] == 6
    # Only settlement quality is withheld.
    assert metrics["mean_alpha"] is None
    assert metrics["directional_coverage"] == {"numerator": 0, "denominator": 0, "value": None}


def test_settlement_needs_case_key_rating_and_body_on_one_entry(tmp_path):
    # One observed entry must satisfy every check on its own: the case key, the
    # run's rating, and the decision body. Facts spread over several entries,
    # none of which satisfies all three, must not settle the case.
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    _log(tmp_path, ("2024-03-10", "Sell", "+3.0% | +2.0% | 5d | resolved:2024-03-18"))
    _audit(tmp_path, case, rating="Buy", config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, _LOG_BODY)
    _json(tmp_path / case["audit_path"], data)

    result = _run(tmp_path, batch)
    row = result["cases"][0]
    # The entry holds the same body but a different rating, so it is not this
    # Buy run's record: no entry satisfies key, rating and body together.
    assert row["run_status"] == "success"
    assert row["decision_link"] == "log_mismatch"
    assert row["settlement_status"] == "unavailable" and row["alpha"] is None
    assert result["metrics"]["mean_alpha"] is None


def test_settlement_ignores_entries_under_another_case_key(tmp_path):
    # A matching body filed under a different trade date belongs to another case.
    batch = _batch(tmp_path)
    case = batch["cases"][0]
    _write_run_log(tmp_path, [("2024-03-11", "AAPL", _LOG_BODY)])
    _settle_log(tmp_path, "AAPL", "2024-03-11", "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    _audit(tmp_path, case, rating="Buy", config=_audit_config())
    data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
    data["decision_log_ref"] = _link(tmp_path, case, _LOG_BODY)
    _json(tmp_path / case["audit_path"], data)

    result = _run(tmp_path, batch)
    row = result["cases"][0]
    # The case key holds no entry at all, so that settled entry is not this case's.
    assert row["decision_link"] == "log_mismatch"
    assert row["settlement_status"] == "unavailable" and row["alpha"] is None
    assert result["metrics"]["mean_alpha"] is None


def test_generic_body_cannot_link_every_case(tmp_path):
    # Several cases share one generic decision body. Only the entry filed under
    # a case's own key may settle it; a neighbour's entry must not.
    body = "Rating: Buy\n\nThe same generic thesis."
    batch = _batch(tmp_path, 3)
    first, second, third = batch["cases"]
    _write_run_log(tmp_path, [(first["trade_date"], "AAPL", body), (third["trade_date"], "AAPL", body)])
    _settle_log(tmp_path, "AAPL", first["trade_date"], "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    _settle_log(tmp_path, "AAPL", third["trade_date"], "+3.0% | +2.0% | 5d | resolved:2024-03-18")
    for case in batch["cases"]:
        _audit(tmp_path, case, rating="Buy", config=_audit_config())
        data = json.loads((tmp_path / case["audit_path"]).read_text(encoding="utf-8"))
        data["decision_log_ref"] = _link(tmp_path, case, body)
        _json(tmp_path / case["audit_path"], data)

    result = _run(tmp_path, batch)
    # The middle case has no entry of its own, so it cannot borrow a settled Alpha.
    assert [row["decision_link"] for row in result["cases"]] == [
        "content_match", "log_mismatch", "content_match"]
    assert [row["alpha"] for row in result["cases"]] == [0.02, None, 0.02]
    assert result["metrics"]["mean_alpha"] == 0.02
    assert result["metrics"]["actual_cases"] == 3
