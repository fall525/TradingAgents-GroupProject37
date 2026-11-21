"""The CLI must use the memory log the same way propagate() does.

The CLI streams the graph itself instead of calling propagate(), so memory steps
that lived only in propagate() never ran on the primary entry point: pending
decisions were not settled, the Portfolio Manager got no past context, and the
finished decision was not recorded. Both paths now build their initial state and
record their decision through the same graph methods.
"""

from __future__ import annotations

import json
from unittest.mock import Mock

import pytest
from langgraph.checkpoint.base import empty_checkpoint
from typer.testing import CliRunner

import cli.run as cli_run
from cli import main as cli_main
from tradingagents.baseline import aggregate_baseline, check_baseline_seed
from tradingagents.graph.checkpointer import checkpoint_step, get_checkpointer, thread_id
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.memory import TradingMemoryLog, settlement


def _bare_graph(tmp_path):
    """A graph without __init__ (no LLM clients), wired to a temp log."""
    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"memory_log_path": str(tmp_path / "trading_memory.md")}
    graph.memory_log = TradingMemoryLog(graph.config)
    graph._log_state = lambda *a: None   # these tests are about the memory log
    return graph


@pytest.mark.unit
def test_record_decision_appends_a_pending_entry(tmp_path):
    graph = _bare_graph(tmp_path)
    graph.record_decision("NVDA", "2026-01-10", {"final_trade_decision": "Rating: Buy\n\nBuy NVDA."})
    entries = graph.memory_log.load_entries()
    assert [(e["ticker"], e["pending"], e["rating"]) for e in entries] == [("NVDA", True, "Buy")]


@pytest.mark.unit
def test_record_decision_skips_a_run_without_a_decision(tmp_path):
    graph = _bare_graph(tmp_path)
    graph.record_decision("NVDA", "2026-01-10", {})
    assert graph.memory_log.load_entries() == []


# --- the CLI path ----------------------------------------------------------------

class _FakeGraph:
    """Records the lifecycle calls run_analysis makes."""

    def __init__(self, resuming=None):
        self.calls = []
        self.graph = self
        self.propagator = self
        self.resuming = resuming      # None: checkpointing off
        self._resuming = False

    def create_run_state(self, ticker, trade_date, asset_type="stock", portfolio=None):
        self.calls.append(("create_run_state", ticker, trade_date))
        return {"messages": [], "company_of_interest": ticker}

    def record_decision(self, ticker, trade_date, final_state):
        self.calls.append(("record_decision", ticker, trade_date, final_state.get("final_trade_decision")))

    def get_graph_args(self, callbacks=None):
        return {}

    def begin_checkpoint(self, *a, **k):
        self._resuming = bool(self.resuming)
        return None if self.resuming is None else "thread"

    def checkpoint_input(self, state):
        return state

    def clear_checkpoint_on_success(self, *a, **k):
        self.calls.append(("clear_checkpoint",))

    def end_checkpoint(self):
        pass

    def stream_run(self, graph_input, **kwargs):
        yield [], {"messages": [], "market_report": "M"}
        yield [], {"messages": [], "final_trade_decision": "Rating: Buy\n\nBuy NVDA.", "final_rating": "Buy"}


class _NullLive:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeBuffer:
    def __init__(self):
        self.messages = []
        self.tool_calls = []
        self.report_sections = {}
        self.agent_status = {}
        self.selected_analysts = []
        self._processed_message_ids = set()

    def init_for_analysis(self, selected_analysts):
        self.selected_analysts = [a.lower() for a in selected_analysts]

    def add_message(self, kind, content):
        self.messages.append((0.0, kind, content))

    def add_tool_call(self, name, args):
        self.tool_calls.append((0.0, name, args))

    def update_report_section(self, *a):
        pass

    def update_agent_status(self, agent, status):
        self.agent_status[agent] = status


def _run_cli(monkeypatch, tmp_path, fake):
    """Drive run_analysis against ``fake``; returns the message buffer."""
    import cli.main as m
    from cli.models import AnalystType

    buffer = _FakeBuffer()
    monkeypatch.setattr(cli_run, "TradingAgentsGraph", lambda *a, **k: fake)
    monkeypatch.setattr(cli_run, "message_buffer", buffer)
    monkeypatch.setattr(cli_run, "create_layout", lambda: None)
    monkeypatch.setattr(cli_run, "update_display", lambda *a, **k: None)
    monkeypatch.setattr(cli_run, "Live", _NullLive)
    monkeypatch.setattr(cli_run, "get_user_selections", lambda flags=None: {
        "ticker": "NVDA", "analysis_date": "2026-01-10",
        "analysts": [AnalystType.MARKET], "asset_type": "stock",
    })
    monkeypatch.setattr(cli_run, "_build_run_config", lambda selections, checkpoint: {
        "data_cache_dir": str(tmp_path / "cache"), "results_dir": str(tmp_path / "results"),
    })
    monkeypatch.setattr(m.typer, "prompt", lambda *a, **k: "N")
    cli_run.run_analysis()
    return buffer


@pytest.mark.unit
def test_cli_run_uses_the_memory_log_like_propagate(tmp_path, monkeypatch):
    fake = _FakeGraph()
    _run_cli(monkeypatch, tmp_path, fake)

    assert fake.calls == [
        ("create_run_state", "NVDA", "2026-01-10"),
        # The decision is recorded from the merged stream, before the checkpoint
        # is cleared, matching propagate().
        ("record_decision", "NVDA", "2026-01-10", "Rating: Buy\n\nBuy NVDA."),
        ("clear_checkpoint",),
    ]


@pytest.mark.unit
@pytest.mark.parametrize("final_fields, status, audit_rating, settlement_status", [
    pytest.param({}, "failed", None, "unavailable", id="missing_decision"),
    pytest.param({"final_trade_decision": " \t\n"}, "failed", "REVIEW", "unavailable", id="blank_decision"),
    pytest.param({"final_trade_decision": " \t\n", "final_rating": "Buy"},
                 "failed", "Buy", "unavailable", id="blank_with_rating"),
    pytest.param({"final_trade_decision": "Rating: Buy", "final_rating": "UNKNOWN"},
                 "failed", None, "unavailable", id="invalid_explicit_rating"),
    pytest.param({"final_trade_decision": "Rating: Buy\n\nSynthetic decision.", "final_rating": "Buy"},
                 "success", "Buy", "pending", id="valid_rating"),
    pytest.param({"final_trade_decision": "Needs human review.", "final_rating": "REVIEW"},
                 "review_required", "REVIEW", "unscored", id="valid_review"),
])
def test_m4_a3_terminal_decision_side_effects(tmp_path, monkeypatch, final_fields, status, audit_rating,
                                            settlement_status):
    """Require consistent terminal side effects using a fake stream and real persistence."""
    from test.offline.test_baseline import _batch, _json

    ticker, day, signature = "NVDA", "2026-01-10", "terminal-fixture"
    cache = tmp_path / "cache"
    # A real run keeps its Decision Log under results_dir; the manifest's own
    # directory is that base, so the Audit records the reference on its own.
    results = tmp_path
    log_path = tmp_path / "memory" / "decisions.md"
    config = {"data_cache_dir": str(cache), "results_dir": str(results),
              "memory_log_path": str(log_path), "checkpoint_enabled": True}

    class Graph(_FakeGraph):
        record_decision = TradingAgentsGraph.record_decision
        _log_state = TradingAgentsGraph._log_state
        run_settings = TradingAgentsGraph.run_settings
        clear_checkpoint_on_success = TradingAgentsGraph.clear_checkpoint_on_success
        selected_analysts = ("market",)

        def _run_signature(self, asset_type, portfolio):
            return signature

        def stream_run(self, graph_input, **kwargs):
            yield [], {
                "company_of_interest": ticker, "trade_date": day, "market_report": "M",
                "sentiment_report": "", "news_report": "", "fundamentals_report": "",
                "investment_debate_state": {"bull_history": "", "bear_history": "", "history": "",
                                            "current_response": ""},
                "trader_investment_plan": "T", "investment_plan": "P",
                "risk_debate_state": {"aggressive_history": "", "conservative_history": "",
                                      "neutral_history": "", "history": ""},
                **final_fields,
            }

    graph = Graph(resuming=True)
    graph.config = config
    graph.memory_log = memory = TradingMemoryLog(config)
    with get_checkpointer(cache, ticker) as saver:
        checkpoint_config = {"configurable": {"thread_id": thread_id(ticker, day, signature), "checkpoint_ns": ""}}
        saver.put(checkpoint_config, empty_checkpoint(), {"step": 1}, {})
    assert checkpoint_step(cache, ticker, day, signature) == 1

    actual = cli_run.run_analysis
    monkeypatch.setattr(cli_run, "run_analysis", lambda: None)
    _run_cli(monkeypatch, tmp_path, graph)
    monkeypatch.setattr(cli_run, "run_analysis", actual)
    monkeypatch.setattr(cli_main, "run_analysis", actual)
    monkeypatch.setattr(cli_run, "unattended_gaps", lambda flags: [])
    monkeypatch.setattr(cli_run, "_build_run_config", lambda selections, checkpoint: config)
    result = CliRunner().invoke(cli_main.app, [])

    audit_path, = results.rglob("run_audit.json")
    facts = json.loads(audit_path.read_text(encoding="utf-8"))
    failed = status == "failed"
    assert result.exit_code == (1 if failed else 0), result.output
    assert (facts["run"]["status"], facts["run"]["audit_status"]) == (status, "complete")
    assert facts["result"] == {"final_rating": audit_rating,
                               "has_final_decision": bool(final_fields.get("final_trade_decision"))}

    state_log = results / ticker / "TradingAgentsStrategy_logs" / f"full_states_log_{day}.json"
    assert (state_log.exists(), log_path.exists(), checkpoint_step(cache, ticker, day, signature)) == (
        not failed, not failed, 1 if failed else None,
    )

    batch = _batch(tmp_path)
    batch["cases"][0].update(case_id="terminal-fixture", ticker=ticker, trade_date=day,
                             audit_path=audit_path.relative_to(tmp_path).as_posix(), run_id=facts["run"]["run_id"])
    batch["decision_log"] = log_path.relative_to(tmp_path).as_posix()
    manifest = _json(tmp_path / "manifest.json", batch)

    if failed:
        error, = facts["reliability"]["errors"]
        assert error["exception_type"] == "RuntimeError"
        assert memory.load_entries() == memory.get_pending_entries() == []
        check_baseline_seed(manifest)
        fetch_returns = Mock()
        monkeypatch.setattr(settlement, "fetch_returns", fetch_returns)
        reflector = Mock()
        assert settlement.settle_pending(ticker, memory, reflector, config).settled == []
        fetch_returns.assert_not_called()
        reflector.reflect_on_final_decision.assert_not_called()
        assert memory.get_past_context(ticker) == ""
    else:
        assert facts["reliability"]["errors"] == []
        saved_state = json.loads(state_log.read_text(encoding="utf-8"))
        assert saved_state["final_trade_decision"] == final_fields["final_trade_decision"]
        assert saved_state["final_rating"] == audit_rating
        entry, = memory.get_pending_entries()
        assert (entry["ticker"], entry["date"], entry["rating"]) == (ticker, day, audit_rating)
        assert entry["decision"] == final_fields["final_trade_decision"]
        with pytest.raises(ValueError, match="Decision log seed overlaps planned cases"):
            check_baseline_seed(manifest)

    aggregate = aggregate_baseline(manifest, output_dir=tmp_path / "baseline")
    row, = aggregate["cases"]
    assert row["run_status"] == status and row["final_rating"] == audit_rating
    assert row["settlement_status"] == settlement_status and row["alpha"] is None
    assert aggregate["metrics"]["outcomes"][status]["count"] == 1
    assert aggregate["metrics"]["mean_alpha"] is None

    if failed:
        memory.store_decision(ticker, day, "Rating: Sell", "Sell")
        rerun_entry, = memory.get_pending_entries()
        assert (rerun_entry["ticker"], rerun_entry["date"], rerun_entry["rating"]) == (ticker, day, "Sell")
        assert rerun_entry["decision"] == "Rating: Sell"


@pytest.mark.unit
@pytest.mark.parametrize("resuming, said", [(True, "resuming"), (False, "starting fresh")])
def test_the_cli_run_says_whether_it_resumed(tmp_path, monkeypatch, resuming, said):
    """The README promises the run view tells a resumed run from a fresh one."""
    buffer = _run_cli(monkeypatch, tmp_path, _FakeGraph(resuming=resuming))

    assert any(said in text.lower() for _, kind, text in buffer.messages if kind == "System")


@pytest.mark.unit
def test_a_run_without_checkpointing_says_nothing_about_resuming(tmp_path, monkeypatch):
    buffer = _run_cli(monkeypatch, tmp_path, _FakeGraph())

    assert not any("resum" in text.lower() or "fresh" in text.lower() for _, _, text in buffer.messages)


@pytest.mark.unit
def test_recording_a_run_writes_its_state_log(tmp_path):
    """The CLI records a run through record_decision, so the state log is written there."""
    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"results_dir": str(tmp_path), "llm_provider": "openai", "deep_think_llm": "d",
                    "quick_think_llm": "q", "max_debate_rounds": 1, "max_risk_discuss_rounds": 1,
                    "output_language": "English", "data_vendors": {}, "tool_vendors": {}}
    graph.selected_analysts = ("market",)
    graph.memory_log = TradingMemoryLog({"memory_log_path": str(tmp_path / "m.md")})
    state = {"company_of_interest": "NVDA", "trade_date": "2026-09-23", "market_report": "M",
             "sentiment_report": "", "news_report": "", "fundamentals_report": "",
             "investment_debate_state": {"bull_history": "", "bear_history": "", "history": "",
                                         "current_response": ""},
             "trader_investment_plan": "T", "investment_plan": "P",
             "risk_debate_state": {"aggressive_history": "", "conservative_history": "",
                                   "neutral_history": "", "history": ""},
             "final_trade_decision": "**Rating**: Hold", "final_rating": "Hold"}

    graph.record_decision("NVDA", "2026-09-23", state)

    assert list(tmp_path.glob("NVDA/TradingAgentsStrategy_logs/full_states_log_2026-09-23.json"))
