"""M2-T01..T04: audit lifecycle, deterministic outcomes and safe evidence."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from typer.testing import CliRunner

from cli import audit
from cli.audit import AuditSession, classify_outcome, render_markdown
from cli.stats_handler import StatsCallbackHandler
from tradingagents import default_config
from tradingagents.reliability import (
    ErrorCategory,
    classify_error,
    current_recovery_budget,
    record_failure,
    record_fallback,
    record_reliability,
)

pytestmark = pytest.mark.unit


def _begin(tmp_path, **config):
    return AuditSession.begin(run_dir=tmp_path / "run", descriptor={
        "ticker": "AAPL", "trade_date": "2024-03-15"},
        config={"results_dir": str(tmp_path), "llm_provider": "openai", **config},
        stats_handler=StatsCallbackHandler())


@pytest.mark.parametrize("state,status", [
    ({"final_trade_decision": "Rating: Buy"}, "success"),
    ({"final_trade_decision": "Unclear", "final_rating": "REVIEW"}, "review_required"),
    ({}, "failed"), ({"final_rating": "REVIEW"}, "failed"),
    ({"final_trade_decision": ""}, "failed"),
    ({"final_trade_decision": "data", "final_rating": "UNKNOWN"}, "failed"),
])
def test_t01_outcome_requires_real_decision(state, status):
    assert classify_outcome(state) == status


def test_t02_running_terminal_same_object_atomic_and_idempotent(tmp_path, monkeypatch):
    replacements = []
    real_replace = audit.os.replace
    def replace(source, target):
        assert source.parent == target.parent
        replacements.append(target.name)
        real_replace(source, target)
    monkeypatch.setattr(audit.os, "replace", replace)
    session = _begin(tmp_path)
    folder = tmp_path / "run/audit"
    assert json.loads((folder / "run_audit.json").read_text(encoding="utf-8"))["run"]["status"] == "running"
    record_fallback(component="Trader", operation="test", from_target="structured", to_target="free_text",
                    reason_category=ErrorCategory.SCHEMA_PARSE, guarantee_degraded=True)
    final = session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
    assert session.finish(status="failed") is final
    assert current_recovery_budget() is None
    assert json.loads((folder / "run_audit.json").read_text(encoding="utf-8")) == final
    assert (folder / "run_audit.md").read_text(encoding="utf-8") == render_markdown(final)
    assert replacements == ["run_audit.json", "run_audit.md", "run_audit.json"]
    assert final["reliability"]["technical_fallback_count"] == 1
    assert not list(folder.glob(".audit-*"))


@pytest.mark.parametrize("when", ["begin", "finish"])
def test_t02_audit_io_failure_never_disables_budget_or_changes_result(tmp_path, monkeypatch, when):
    original = AuditSession._write
    if when == "begin":
        monkeypatch.setattr(AuditSession, "_write", Mock(side_effect=OSError("private path")))
    session = _begin(tmp_path, app_retry_max_attempts=0)
    assert current_recovery_budget() is session.budget
    if when == "finish":
        monkeypatch.setattr(AuditSession, "_write", Mock(side_effect=OSError("private path")))
    result = session.finish(status="success", final_state={"final_trade_decision": "Rating: Hold"})
    assert result["run"]["status"] == "success"
    assert result["run"]["audit_status"] == "incomplete" and session.audit_incomplete
    assert current_recovery_budget() is None
    monkeypatch.setattr(AuditSession, "_write", original)


def test_t03_sensitive_inputs_do_not_enter_artifacts(tmp_path):
    session = _begin(tmp_path, api_key="sk-CANARY", backend_url="https://user:CANARY@host",
                     headers={"Authorization": "Bearer CANARY"}, quick_think_llm="sk-CANARY",
                     data_vendors={"news_data": "https://CANARY", "fundamental_data": "/home/CANARY/private",
                                   "macro_data": "wss://CANARY", "prompt": "CANARY"},
                     tool_vendors={"Authorization": "CANARY"})
    session.finish(status="failed", final_state={"prompt": "CANARY", "response": "CANARY"},
                   error=RuntimeError("Authorization: Bearer CANARY raw body"))
    for path in (tmp_path / "run/audit").iterdir():
        text = path.read_text(encoding="utf-8")
        assert "CANARY" not in text and str(tmp_path) not in text and "Authorization" not in text


def test_m4_a2_unknown_failure_type_reaches_final_audit(tmp_path):
    session = _begin(tmp_path)
    error = RuntimeError("Authorization: Bearer CANARY_TOKEN; private provider body")
    for failure in (error, error, TimeoutError("CANARY timeout")):
        record_failure(classify_error(failure, component="data_router", operation="get_stock_data"))
    record_reliability("failure", category="unknown", component="data_router", operation="legacy_read")

    facts = session.finish(status="failed", error=error)
    assert facts["run"]["status"] == "failed"
    assert facts["reliability"]["errors"] == [
        {"category": "timeout", "component": "data_router", "operation": "get_stock_data", "count": 1},
        {"category": "unknown", "component": "cli", "operation": "run_analysis", "count": 1,
         "exception_type": "RuntimeError"},
        {"category": "unknown", "component": "data_router", "operation": "get_stock_data", "count": 2,
         "exception_type": "RuntimeError"},
        {"category": "unknown", "component": "data_router", "operation": "legacy_read", "count": 1},
    ]
    folder = tmp_path / "run/audit"
    json_text = (folder / "run_audit.json").read_text(encoding="utf-8")
    markdown = (folder / "run_audit.md").read_text(encoding="utf-8")
    assert json.loads(json_text) == facts
    assert markdown == render_markdown(facts)
    for text in (json_text, markdown):
        assert all(value not in text for value in ("CANARY", "Authorization", "private provider body", "Traceback"))


@pytest.mark.parametrize("names", [
    pytest.param(("Injected\nType",), id="multiline"),
    pytest.param(("T" * 65,), id="overlong"),
    pytest.param(("ghp_CANARYNotARealToken",), id="credential_prefix"),
    pytest.param(("SecretTokenError",), id="sensitive_identifier"),
    pytest.param((123,), id="not_a_string"),
    pytest.param(("RuntimeError", "RequestException", "RuntimeError"), id="mixed_types"),
    pytest.param(("RuntimeError", None), id="mixed_with_legacy"),
])
def test_m4_a2_omits_unsafe_or_ambiguous_exception_types(tmp_path, names):
    session = _begin(tmp_path)
    for name in names:
        metadata = {} if name is None else {"exception_type": name}
        record_reliability("failure", category="unknown", component="data_router", operation="read", **metadata)
    facts = session.finish(status="failed")
    assert facts["reliability"]["errors"] == [
        {"category": "unknown", "component": "data_router", "operation": "read", "count": len(names)},
    ]


def test_t03_path_escape_is_not_written(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    session = AuditSession.begin(run_dir=outside, descriptor={"ticker": "../x", "trade_date": "2024-03-15"},
                                 config={"results_dir": str(tmp_path)}, stats_handler=StatsCallbackHandler())
    session.finish(status="success")
    assert session.audit_incomplete and not outside.exists()


@pytest.mark.parametrize("layout, expected", [
    ("default", "../memory/trading_memory.md"),
    ("inside_results", "memory/custom.md"),
    ("missing", None),
    ("directory", None),
    ("external", None),
    ("traversal", None),
    ("other_sibling_log", None),
    ("other_results_root", None),
])
def test_m4_a1_decision_log_artifact(tmp_path, monkeypatch, layout, expected):
    home = tmp_path / ".tradingagents"
    monkeypatch.setattr(default_config, "_TRADINGAGENTS_HOME", str(home))
    monkeypatch.delenv("TRADINGAGENTS_RESULTS_DIR", raising=False)
    monkeypatch.delenv("TRADINGAGENTS_MEMORY_LOG_PATH", raising=False)
    config = default_config.build_default_config()
    override = {
        "inside_results": home / "logs/memory/custom.md",
        "external": tmp_path / "unrelated/memory/trading_memory.md",
        "traversal": home / "logs/../../unrelated/memory/trading_memory.md",
        "other_sibling_log": home / "memory/other.md",
    }.get(layout)
    if override is not None:
        config["memory_log_path"] = str(override)
    if layout == "other_results_root":
        config["results_dir"] = str(home / "custom_results")

    results_dir = Path(config["results_dir"])
    session = _begin(results_dir, **config)
    audit_json = results_dir / "run/audit/run_audit.json"
    assert json.loads(audit_json.read_text(encoding="utf-8"))["artifacts"]["paths"] == []

    log_path = Path(config["memory_log_path"]).resolve()
    if layout == "directory":
        log_path.mkdir(parents=True)
    elif layout != "missing":
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("private decision body", encoding="utf-8")

    facts = session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
    assert facts["run"]["status"] == "success"
    assert facts["run"]["audit_status"] == "complete"
    assert facts["artifacts"] == {"base": "results_dir", "paths": [expected] if expected else []}
    if expected:
        assert (results_dir / expected).resolve() == log_path
    json_text = audit_json.read_text(encoding="utf-8")
    markdown = audit_json.with_suffix(".md").read_text(encoding="utf-8")
    assert json.loads(json_text) == facts
    assert markdown == render_markdown(facts)
    for output in (json_text, markdown):
        assert str(tmp_path) not in output and tmp_path.as_posix() not in output
        assert "private decision body" not in output


def test_t04_usage_zero_partial_unknown_and_immutable_snapshot():
    stats = StatsCallbackHandler()
    assert stats.audit_snapshot()["usage_coverage"] is None
    stats.on_llm_start({}, ["private"])
    assert stats.audit_snapshot()["total_tokens"] is None
    message = AIMessage("", usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})
    stats.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
    assert stats.audit_snapshot()["total_tokens"] == 0
    stats.on_chat_model_start({}, [[]])
    assert stats.audit_snapshot()["usage_coverage"] == 0.5
    assert stats.audit_snapshot()["usage_status"] == "partial"
    assert stats.audit_snapshot()["sdk_attempts"] == "not_available"
    with pytest.raises(TypeError):
        stats.audit_snapshot()["llm_calls"] = 999
    assert stats.get_stats() == {"llm_calls": 2, "tool_calls": 0, "tokens_in": 0, "tokens_out": 0}


@pytest.mark.parametrize("case,status,exit_code", [
    ("success", "success", 0), ("review", "review_required", 0),
    ("missing", "failed", 1), ("error", "failed", 1),
    ("construct", "failed", 1), ("interrupt", "interrupted", 130),
])
def test_t01_actual_cli_four_states_and_constructor_failure(monkeypatch, tmp_path, case, status, exit_code):
    import cli.main as main
    import cli.run as run
    from test.offline.test_cli_memory_log import _FakeGraph, _run_cli

    class Graph(_FakeGraph):
        def stream_run(self, *a, **kw):
            if case == "error":
                raise TimeoutError("CANARY original failure")
            if case == "interrupt":
                raise KeyboardInterrupt()
            state = {} if case == "missing" else {
                "final_trade_decision": "Rating: Hold", "final_rating": "REVIEW" if case == "review" else "Hold"}
            yield [], state

    fake = Graph()
    # Existing helper wires real run_analysis to fake graph/buffer, and normally
    # executes immediately. Capture that call only while installing its fakes.
    actual = run.run_analysis
    monkeypatch.setattr(run, "run_analysis", lambda: None)
    _run_cli(monkeypatch, tmp_path, fake)
    monkeypatch.setattr(run, "run_analysis", actual)
    monkeypatch.setattr(main, "run_analysis", actual)
    monkeypatch.setattr(run, "unattended_gaps", lambda flags: [])
    if case == "construct":
        monkeypatch.setattr(run, "TradingAgentsGraph", Mock(side_effect=RuntimeError("CANARY constructor")))
    result = CliRunner().invoke(main.app, [])
    assert result.exit_code == exit_code, result.output
    paths = list((tmp_path / "results").rglob("run_audit.json"))
    assert len(paths) == 1
    facts = json.loads(paths[0].read_text(encoding="utf-8"))
    assert facts["run"]["status"] == status
    assert facts["run"]["audit_status"] == "complete"
    assert "CANARY" not in result.output and "CANARY" not in str(facts)
    assert current_recovery_budget() is None
    if case in {"success", "review"}:
        assert [call[0] for call in fake.calls] == ["create_run_state", "record_decision", "clear_checkpoint"]


def test_t01_repeated_cli_runs_have_distinct_audit_directories(monkeypatch, tmp_path):
    from test.offline.test_cli_memory_log import _FakeGraph, _run_cli
    _run_cli(monkeypatch, tmp_path, _FakeGraph())
    _run_cli(monkeypatch, tmp_path, _FakeGraph())
    paths = list((tmp_path / "results").rglob("run_audit.json"))
    assert len(paths) == 2 and paths[0].parent != paths[1].parent


def test_t02_audit_finishes_restoring_outer_scope_and_recorder(tmp_path):
    from tradingagents.reliability import (
        RecoveryBudget,
        fallback_recording_scope,
        reliability_scope,
    )
    outer_budget, outer_records = RecoveryBudget(2), []
    with reliability_scope(outer_budget), fallback_recording_scope(outer_records.append):
        session = _begin(tmp_path)
        assert current_recovery_budget() is session.budget
        session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
        assert current_recovery_budget() is outer_budget
        record_fallback(component="Trader", operation="test", from_target="structured", to_target="free_text",
                        reason_category=ErrorCategory.SCHEMA_PARSE)
    assert len(outer_records) == 1 and current_recovery_budget() is None


def test_t01_cli_audit_write_failure_preserves_business_exception(monkeypatch, tmp_path, capsys):
    from test.offline.test_cli_memory_log import _FakeGraph, _run_cli
    error = TimeoutError("business failure")
    class Graph(_FakeGraph):
        def stream_run(self, *a, **k):
            raise error
            yield
    monkeypatch.setattr(AuditSession, "_write", Mock(side_effect=OSError("audit failure")))
    with pytest.raises(TimeoutError) as caught:
        _run_cli(monkeypatch, tmp_path, Graph())
    assert caught.value is error and "audit_incomplete" in capsys.readouterr().out
    assert current_recovery_budget() is None


@pytest.mark.parametrize("mode", ["saved", "html", "declined", "failed", "outside"])
def test_pr3_actual_saved_report_is_linked_after_finish_without_history(monkeypatch, tmp_path, mode):
    import cli.run as run
    from test.offline.test_cli_memory_log import _FakeGraph, _run_cli
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    results = tmp_path / "results"
    stale = results / "NVDA/2026-01-10/reports/stale.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("old report", encoding="utf-8")

    class Graph(_FakeGraph):
        config = {"results_dir": str(results)}
        default_report_path = TradingAgentsGraph.default_report_path

        def run_settings(self):
            return {}

        def save_reports(self, state, ticker, save_path, html=True):
            if mode == "failed":
                raise OSError("CANARY save failed")
            if mode == "outside":
                save_path = tmp_path / "CANARY-untrusted"
            return TradingAgentsGraph.save_reports(self, state, ticker, save_path, html=html)

    graph = Graph()
    actual = run.run_analysis
    monkeypatch.setattr(run, "run_analysis", lambda: None)
    _run_cli(monkeypatch, tmp_path, graph)
    monkeypatch.setattr(run, "run_analysis", actual)
    actual(flags={"save": mode != "declined", "show": False, "html": mode == "html"})
    audit_file = next(results.rglob("run_audit.json"))
    facts = json.loads(audit_file.read_text(encoding="utf-8"))
    paths = facts["artifacts"]["paths"]
    assert facts["run"]["status"] == "success" and facts["run"]["audit_status"] == "complete"
    assert stale.relative_to(results).as_posix() not in paths
    assert "CANARY" not in str(facts) and str(tmp_path) not in str(facts)
    if mode in {"saved", "html"}:
        report = next((results / "reports").rglob("complete_report.md"))
        expected = {report.relative_to(results).as_posix()}
        if mode == "html":
            expected.add(report.with_suffix(".html").relative_to(results).as_posix())
        assert set(paths) == expected
    else:
        assert paths == []
    assert audit_file.with_suffix(".md").read_text(encoding="utf-8") == render_markdown(facts)
    assert current_recovery_budget() is None


def test_pr3_artifact_update_io_failure_preserves_terminal_facts(tmp_path, monkeypatch):
    session = _begin(tmp_path)
    final = session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
    ended = final["run"]["ended_at"]
    report = tmp_path / "reports/complete_report.md"
    report.parent.mkdir()
    report.write_text("private report body", encoding="utf-8")
    monkeypatch.setattr(session, "_write", Mock(side_effect=OSError("CANARY audit failure")))
    session.record_saved_reports([report])
    assert session.final["run"]["status"] == "success" and session.final["run"]["ended_at"] == ended
    assert session.audit_incomplete and session.final["run"]["audit_status"] == "incomplete"
    assert "CANARY" not in str(session.final) and "private report body" not in str(session.final)
    assert current_recovery_budget() is None
