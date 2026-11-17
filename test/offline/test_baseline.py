"""Approved BAS-001 offline cases M3-T01 through M3-T10."""

import csv
import json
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


def _audit(root, case, *, status="success", rating="Buy", duration=10, calls=2, known=1, tokens=120):
    run_id = f"run-{case['case_id']}"
    case.update(run_id=run_id, audit_path=f"runs/{run_id}/audit/run_audit.json")
    return _json(root / case["audit_path"], {
        "schema_version": "1.0",
        "run": {"run_id": run_id, "ticker": case["ticker"], "trade_date": case["trade_date"],
                "status": status, "audit_status": "complete", "duration_seconds": duration},
        "usage": {"llm_calls": calls, "total_tokens": tokens, "usage_known_calls": known,
                  "usage_status": "unknown" if not known else "complete" if known == calls else "partial"},
        "result": {"final_rating": rating}, "artifacts": {"base": "results_dir", "paths": []},
    })


def _log(root, *rows):
    # Same tag format and block separator as TradingMemoryLog.
    (root / "decisions.md").write_text(
        "".join(f"[{date} | AAPL | {rating} | {outcome}]\n\nDECISION:\nprivate body"
                "\n\n<!-- ENTRY_END -->\n\n" for date, rating, outcome in rows), encoding="utf-8",
    )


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
        run_dir=run_dir, descriptor=unknown, config={"results_dir": base}, stats_handler=None,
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
