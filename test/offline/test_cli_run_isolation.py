"""A reused CLI buffer must not write a later run into an earlier directory."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

import cli.display as display
import cli.run as cli_run
from cli.display import MessageBuffer
from cli.models import AnalystType
from cli.stats_handler import StatsCallbackHandler

METHODS = ("add_message", "add_tool_call", "update_report_section")


class QuietLive:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class LocalGraph:
    """Replace external analysis while running the actual CLI execution path."""

    def __init__(self, error=None):
        self.propagator = self
        self.error = error
        self.ended = False
        self.recorded = False
        self.cleared = False

    def create_run_state(self, ticker, trade_date, asset_type, portfolio):
        self.ticker = ticker
        return {"company_of_interest": ticker, "trade_date": trade_date}

    def get_graph_args(self, callbacks=None):
        return {}

    def begin_checkpoint(self, *args):
        return None

    def checkpoint_input(self, state):
        return state

    def stream_run(self, state, **kwargs):
        yield [AIMessage(content=f"Observation for {self.ticker}", id=f"message-{self.ticker}")], {
            "market_report": f"Market evidence for {self.ticker}",
        }
        if self.error is not None:
            raise self.error
        yield [AIMessage(content="", tool_calls=[{
            "name": "read_evidence", "args": {"symbol": self.ticker},
            "id": f"tool-{self.ticker}",
        }])], {
            "investment_debate_state": {
                "bull_history": f"Bull argument for {self.ticker}",
                "bear_history": f"Bear argument for {self.ticker}",
            },
            "investment_plan": f"Research plan for {self.ticker}",
        }
        yield [], {"trader_investment_plan": f"Candidate for {self.ticker}"}
        yield [], {
            "risk_debate_state": {
                "aggressive_history": f"Aggressive view for {self.ticker}",
                "conservative_history": f"Conservative view for {self.ticker}",
                "neutral_history": f"Neutral view for {self.ticker}",
            },
            "final_trade_decision": f"Rating: Hold\nDecision for {self.ticker}",
            "final_rating": "Hold",
        }

    def record_decision(self, *args):
        self.recorded = True

    def clear_checkpoint_on_success(self, *args):
        self.cleared = True

    def end_checkpoint(self):
        self.ended = True


@pytest.fixture
def run_harness(monkeypatch, tmp_path):
    buffer = MessageBuffer()
    graphs = []
    next_error = [None]

    def graph_factory(*args, **kwargs):
        graph = LocalGraph(next_error[0])
        graphs.append(graph)
        return graph

    monkeypatch.setattr(cli_run, "TradingAgentsGraph", graph_factory)
    monkeypatch.setattr(cli_run, "message_buffer", buffer)
    monkeypatch.setattr(display, "message_buffer", buffer)
    monkeypatch.setattr(cli_run, "create_layout", lambda: None)
    monkeypatch.setattr(cli_run, "update_display", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli_run, "Live", QuietLive)

    def execute(ticker, error=None):
        next_error[0] = error
        return cli_run._execute_analysis(
            {"ticker": ticker, "analysis_date": "2026-11-01", "asset_type": "stock",
             "analysts": [AnalystType.MARKET]},
            {"results_dir": str(tmp_path)}, StatsCallbackHandler(), None,
        )

    return SimpleNamespace(buffer=buffer, graphs=graphs, execute=execute, root=tmp_path)


def files_at(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def assert_bindings_restored(buffer, originals):
    for name, original in originals.items():
        assert getattr(buffer, name) == original
        assert name not in vars(buffer)


def test_same_real_buffer_keeps_previous_run_files_unchanged(run_harness):
    harness = run_harness
    originals = {name: getattr(harness.buffer, name) for name in METHODS}
    first_state, _, _ = harness.execute("FIRST")
    first_root = harness.root / "FIRST/2026-11-01"
    first_files = files_at(first_root)
    assert_bindings_restored(harness.buffer, originals)

    second_state, _, _ = harness.execute("SECOND")
    assert files_at(first_root) == first_files
    second_files = files_at(harness.root / "SECOND/2026-11-01")
    assert first_files["reports/market_report.md"] == b"Market evidence for FIRST"
    assert second_files["reports/market_report.md"] == b"Market evidence for SECOND"
    assert b"symbol=FIRST" in first_files["message_tool.log"]
    assert b"symbol=SECOND" in second_files["message_tool.log"]
    assert b"SECOND" not in first_files["message_tool.log"]
    assert first_state["final_rating"] == second_state["final_rating"] == "Hold"
    assert all(graph.ended and graph.recorded and graph.cleared for graph in harness.graphs)
    assert_bindings_restored(harness.buffer, originals)


@pytest.mark.parametrize("error_type", [TimeoutError, KeyboardInterrupt])
def test_failed_run_releases_writers_before_the_next_run(run_harness, error_type):
    harness = run_harness
    originals = {name: getattr(harness.buffer, name) for name in METHODS}
    failure = error_type("Local run interrupted")
    with pytest.raises(error_type) as caught:
        harness.execute("FIRST", failure)
    assert caught.value is failure
    assert harness.graphs[0].ended
    assert not harness.graphs[0].recorded and not harness.graphs[0].cleared
    assert_bindings_restored(harness.buffer, originals)
    first_root = harness.root / "FIRST/2026-11-01"
    first_files = files_at(first_root)

    harness.execute("SECOND")
    assert files_at(first_root) == first_files
    assert_bindings_restored(harness.buffer, originals)


def test_live_entry_failure_restores_methods(run_harness, monkeypatch):
    failure = RuntimeError("Display could not start")

    class FailedLive(QuietLive):
        def __enter__(self):
            raise failure

    originals = {name: getattr(run_harness.buffer, name) for name in METHODS}
    with monkeypatch.context() as context:
        context.setattr(cli_run, "Live", FailedLive)
        with pytest.raises(RuntimeError) as caught:
            run_harness.execute("FIRST")
        assert caught.value is failure
    assert_bindings_restored(run_harness.buffer, originals)
    first_root = run_harness.root / "FIRST/2026-11-01"
    first_files = files_at(first_root)
    run_harness.execute("SECOND")
    assert files_at(first_root) == first_files


def test_log_write_failure_restores_methods(run_harness, monkeypatch):
    import builtins

    failure = OSError("Local log could not be written")
    first_root = run_harness.root / "FIRST/2026-11-01"
    original_open = builtins.open

    def fail_log(path, mode="r", *args, **kwargs):
        if Path(path) == first_root / "message_tool.log" and mode == "a":
            raise failure
        return original_open(path, mode, *args, **kwargs)

    originals = {name: getattr(run_harness.buffer, name) for name in METHODS}
    with monkeypatch.context() as context:
        context.setattr(builtins, "open", fail_log)
        with pytest.raises(OSError) as caught:
            run_harness.execute("FIRST")
        assert caught.value is failure
    assert_bindings_restored(run_harness.buffer, originals)
    first_files = files_at(first_root)
    run_harness.execute("SECOND")
    assert files_at(first_root) == first_files


def test_preinstalled_instance_method_is_preserved(run_harness):
    original = run_harness.buffer.add_message
    calls = []

    def installed(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    run_harness.buffer.add_message = installed
    run_harness.execute("FIRST")
    assert calls
    assert run_harness.buffer.add_message is installed
    run_harness.execute("SECOND")
    assert run_harness.buffer.add_message is installed
