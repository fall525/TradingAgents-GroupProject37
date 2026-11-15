"""M2-T05/T06/T07/T09: bounded recovery on actual router and vendor paths."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from yfinance.exceptions import YFRateLimitError

from tradingagents import default_config
from tradingagents.dataflows import router
from tradingagents.dataflows.config import run_config
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import reddit
from tradingagents.dataflows.vendors.yahoo import common
from tradingagents.reliability import (
    RecoveryBudget,
    classify_error,
    current_recovery_budget,
    fallback_recording_scope,
    reliability_scope,
    router_read_scope,
)

pytestmark = pytest.mark.unit


def _failure(exc=None):
    return classify_error(exc or TimeoutError(), component="data_router", operation="get_stock_data")


@pytest.mark.parametrize("value", [-1, True, 1.5, "1.5", "bad", None])
def test_t05_invalid_budget_rejected(value):
    with pytest.raises(ValueError):
        RecoveryBudget(value)


def test_t05_config_default_env_and_validation(monkeypatch):
    monkeypatch.delenv("TRADINGAGENTS_APP_RETRY_MAX_ATTEMPTS", raising=False)
    assert default_config.build_default_config()["app_retry_max_attempts"] == 0
    monkeypatch.setenv("TRADINGAGENTS_APP_RETRY_MAX_ATTEMPTS", "3")
    assert default_config.build_default_config()["app_retry_max_attempts"] == 3
    monkeypatch.setenv("TRADINGAGENTS_APP_RETRY_MAX_ATTEMPTS", "1.5")
    with pytest.raises(ValueError):
        default_config.build_default_config()


def test_t05_budget_concurrent_grants_and_ineligible_calls():
    budget = RecoveryBudget(7)
    for exc in [PermissionError(), ValueError(), RuntimeError()]:
        assert not budget.request_retry(component="data_router", operation="get_stock_data", failure=_failure(exc)).allowed
    assert not budget.request_retry(component="agent", operation="get_stock_data", failure=_failure()).allowed
    assert not budget.request_retry(component="data_router", operation="new_read", failure=_failure()).allowed
    with ThreadPoolExecutor(max_workers=8) as pool:
        permits = list(pool.map(lambda _: budget.request_retry(
            component="data_router", operation="get_stock_data", failure=_failure()), range(40)))
    assert sorted(p.attempt for p in permits if p.allowed) == list(range(1, 8))
    assert budget.snapshot() == {"max_attempts": 7, "attempts_used": 7, "attempts_exhausted": True}
    snapshot = budget.snapshot()
    snapshot["attempts_used"] = 99
    assert budget.snapshot()["attempts_used"] == 7


def _route(monkeypatch, vendors):
    monkeypatch.setitem(router.VENDOR_METHODS, "get_stock_data", vendors)
    return run_config({"data_vendors": {"core_stock_apis": ",".join(vendors)}})


@pytest.mark.parametrize("limit,expected_calls", [(0, 1), (2, 3)])
def test_t06_retry_then_vendor_fallback_has_one_record(monkeypatch, limit, expected_calls):
    primary = Mock(side_effect=TimeoutError("secret HTTP body"))
    secondary = Mock(return_value="data")
    records, events = [], []
    budget = RecoveryBudget(limit)
    with _route(monkeypatch, {"yfinance": primary, "alpha_vantage": secondary}), \
            reliability_scope(budget, events.append), fallback_recording_scope(records.append):
        assert router.route_to_vendor("get_stock_data", "AAPL") == "data"
    assert primary.call_count == expected_calls
    secondary.assert_called_once_with("AAPL")
    assert len(records) == 1 and records[0]["from_target"] == "yfinance"
    assert records[0]["reason_category"] == "timeout"
    assert budget.snapshot()["attempts_used"] == limit
    assert events[-1]["vendor"] == "alpha_vantage" and events[-1]["status"] == "success"
    assert "secret" not in str(events)
    assert len([e for e in events if e["kind"] == "failure"]) == expected_calls


@pytest.mark.parametrize("error", [RuntimeError("unknown"), PermissionError("security"), ValueError("bad input")])
def test_t06_nonrecoverable_preserves_exception_and_never_switches(monkeypatch, error):
    primary, secondary, records = Mock(side_effect=error), Mock(), []
    budget = RecoveryBudget(5)
    with _route(monkeypatch, {"yfinance": primary, "alpha_vantage": secondary}), \
            reliability_scope(budget), fallback_recording_scope(records.append), pytest.raises(type(error)) as caught:
        router.route_to_vendor("get_stock_data")
    assert caught.value is error
    assert primary.call_count == 1 and secondary.call_count == 0 and records == []
    assert budget.snapshot()["attempts_used"] == 0


@pytest.mark.parametrize("errors,prefix", [
    ([NoMarketDataError("X"), NoMarketDataError("X")], "NO_DATA_AVAILABLE:"),
    ([NoMarketDataError("X"), VendorUnavailableError()], "DATA_UNAVAILABLE:"),
    ([VendorUnavailableError(), NoMarketDataError("X")], "DATA_UNAVAILABLE:"),
])
def test_t06_data_sentinels_remain_distinct(monkeypatch, errors, prefix):
    first, second = [Mock(side_effect=e) for e in errors]
    records = []
    with _route(monkeypatch, {"yfinance": first, "alpha_vantage": second}), \
            reliability_scope(RecoveryBudget(0)), fallback_recording_scope(records.append):
        assert router.route_to_vendor("get_stock_data").startswith(prefix)
    assert len(records) == 1 and first.call_count == second.call_count == 1


def test_t06_missing_local_config_keeps_explicit_chain_skip(monkeypatch):
    with _route(monkeypatch, {"alpha_vantage": Mock(side_effect=VendorNotConfiguredError()),
                             "yfinance": Mock(return_value="ok")}), reliability_scope(RecoveryBudget(2)):
        assert router.route_to_vendor("get_stock_data") == "ok"


@pytest.mark.parametrize("limit", [0, 2])
def test_t09_yahoo_internal_owner_no_outer_retry(monkeypatch, limit):
    fetch = Mock(side_effect=YFRateLimitError())
    monkeypatch.setattr(common.time, "sleep", lambda _: None)
    vendor = Mock(side_effect=lambda: common.yf_retry(fetch))
    budget = RecoveryBudget(limit)
    with _route(monkeypatch, {"yfinance": vendor}), reliability_scope(budget):
        result = router.route_to_vendor("get_stock_data")
        assert result.startswith("DATA_UNAVAILABLE:")
        assert f"after {limit} retries" in result
    assert fetch.call_count == 1 + limit
    assert vendor.call_count == 1
    assert budget.snapshot()["attempts_used"] == limit


def test_t09_yahoo_bypass_disabled_in_scope_legacy_outside(monkeypatch):
    fetch = Mock(side_effect=YFRateLimitError())
    monkeypatch.setattr(common.time, "sleep", lambda _: None)
    with reliability_scope(RecoveryBudget(5)), pytest.raises(VendorUnavailableError):
        common.yf_retry(fetch)
    assert fetch.call_count == 1
    fetch.reset_mock()
    with pytest.raises(VendorUnavailableError):
        common.yf_retry(fetch)
    assert fetch.call_count == 4


def test_t09_reddit_bypass_no_retry_in_cli_scope(monkeypatch):
    fetch = Mock(side_effect=HTTPError("https://example.invalid", 429, "limit", {}, None))
    monkeypatch.setattr(reddit, "urlopen", fetch)
    monkeypatch.setattr(reddit.time, "sleep", lambda _: None)
    with reliability_scope(RecoveryBudget(5)):
        assert reddit._fetch_subreddit_rss("AAPL", "stocks", 5, 1) is None
    assert fetch.call_count == 1
    fetch.reset_mock()
    assert reddit._fetch_subreddit_rss("AAPL", "stocks", 5, 1) is None
    assert fetch.call_count == 2


def test_t07_real_toolnode_and_parallel_stream_share_budget(monkeypatch, tmp_path):
    from test.offline.test_graph_end_to_end import ScriptedModel, _graph, offline

    # Reuse the real Graph fixture without invoking its pytest wrapper.
    offline.__wrapped__(monkeypatch, tmp_path)
    seen, events = [], []
    budget = RecoveryBudget(2)
    def read(*args, **kwargs):
        seen.append(current_recovery_budget())
        raise TimeoutError()
    monkeypatch.setitem(router.VENDOR_METHODS["get_stock_data"], "yfinance", read)
    graph = _graph(tmp_path, monkeypatch, ScriptedModel())
    with reliability_scope(budget, events.append), fallback_recording_scope(lambda _: None):
        # stream_run is exactly the CLI's Graph entry point.
        list(graph.stream_run(graph.create_run_state("NVDA", "2026-01-09")))
    assert seen and all(item is budget for item in seen)
    assert budget.snapshot()["attempts_used"] == 2
    assert current_recovery_budget() is None


def test_t07_contexts_keep_distinct_run_budgets():
    first, second = copy_context(), copy_context()
    def observe(limit):
        budget = RecoveryBudget(limit)
        with reliability_scope(budget), router_read_scope("get_stock_data"):
            return current_recovery_budget()
    a, b = first.run(observe, 1), second.run(observe, 3)
    assert a is not b and a.snapshot()["max_attempts"] == 1 and b.snapshot()["max_attempts"] == 3
    assert current_recovery_budget() is None


def test_t06_optional_runtime_error_is_not_disguised_as_data(monkeypatch):
    from tradingagents.dataflows.config import set_config
    error = ValueError("invalid series")
    monkeypatch.setitem(router.VENDOR_METHODS, "get_macro_indicators", {"fred": Mock(side_effect=error)})
    set_config({"data_vendors": {"macro_data": "fred"}})
    with pytest.raises(ValueError) as caught:
        router.route_to_vendor("get_macro_indicators", "cpi")
    assert caught.value is error


def test_t07_simultaneous_runs_have_separate_actual_router_budgets(monkeypatch):
    import threading
    barrier = threading.Barrier(2)
    monkeypatch.setitem(router.VENDOR_METHODS, "get_stock_data", {"yfinance": Mock(side_effect=TimeoutError())})
    def one(limit):
        budget = RecoveryBudget(limit)
        observed = []
        with run_config({"data_vendors": {"core_stock_apis": "yfinance"}}), \
                reliability_scope(budget, observed.append):
            barrier.wait(timeout=5)
            result = router.route_to_vendor("get_stock_data")
            assert result.startswith("DATA_UNAVAILABLE:")
            assert current_recovery_budget() is budget
        assert current_recovery_budget() is None
        return budget.snapshot()["attempts_used"], len([x for x in observed if x["kind"] == "failure"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(one, [1, 3])) == [(1, 2), (3, 4)]


def test_t06_repeated_vendor_name_is_not_a_fallback_or_free_retry(monkeypatch):
    primary, records = Mock(side_effect=TimeoutError()), []
    monkeypatch.setitem(router.VENDOR_METHODS, "get_stock_data", {"yfinance": primary})
    with run_config({"data_vendors": {"core_stock_apis": "yfinance,yfinance"}}), \
            reliability_scope(RecoveryBudget(0)), fallback_recording_scope(records.append):
        assert router.route_to_vendor("get_stock_data").startswith("DATA_UNAVAILABLE:")
    assert primary.call_count == 1 and records == []


@pytest.mark.parametrize("kind,category", [("Timeout", "timeout"), ("ConnectionError", "provider_unavailable")])
@pytest.mark.parametrize("limit", [0, 2])
def test_pr3_real_curl_types_preserve_category_and_configured_fallback(monkeypatch, kind, category, limit):
    from curl_cffi.requests import exceptions

    error = getattr(exceptions, kind)("CANARY transport body")
    assert classify_error(error, component="test", operation="read").category.value == category
    fetch, backup, records, events = Mock(side_effect=error), Mock(return_value="backup"), [], []
    budget = RecoveryBudget(limit)
    with _route(monkeypatch, {"yfinance": lambda: common.yf_retry(fetch), "alpha_vantage": backup}), \
            reliability_scope(budget, events.append), fallback_recording_scope(records.append):
        assert router.route_to_vendor("get_stock_data") == "backup"
    assert fetch.call_count == 1 and backup.call_count == 1
    assert budget.snapshot()["attempts_used"] == 0
    assert len(records) == 1 and records[0]["reason_category"] == category
    assert [event["category"] for event in events if event["kind"] == "failure"] == [category]
    assert "CANARY" not in str(events)


def test_pr3_unknown_curl_request_error_remains_fail_closed(monkeypatch):
    from curl_cffi.requests.exceptions import RequestException

    error = RequestException("CANARY unknown transport")
    fetch, backup, records = Mock(side_effect=error), Mock(), []
    budget = RecoveryBudget(3)
    with _route(monkeypatch, {"yfinance": lambda: common.yf_retry(fetch), "alpha_vantage": backup}), \
            reliability_scope(budget), fallback_recording_scope(records.append), pytest.raises(RequestException) as caught:
        router.route_to_vendor("get_stock_data")
    assert caught.value is error and classify_error(error, component="test", operation="read").category.value == "unknown"
    assert fetch.call_count == 1 and backup.call_count == 0 and records == []
    assert budget.snapshot()["attempts_used"] == 0


@pytest.mark.parametrize("provider", ["yfinance", "alpha_vantage"])
@pytest.mark.parametrize("limit", [0, 2])
def test_pr3_real_rate_limits_keep_audit_category_and_bounded_single_fallback(monkeypatch, tmp_path, provider, limit):
    from cli.audit import AuditSession
    from cli.stats_handler import StatsCallbackHandler
    from tradingagents.dataflows.vendors.alpha_vantage import common as alpha

    monkeypatch.setattr(common.time, "sleep", lambda _: None)
    if provider == "yfinance":
        fetch = Mock(side_effect=YFRateLimitError())
        def primary():
            return common.yf_retry(fetch)
        other = "alpha_vantage"
    else:
        monkeypatch.setattr(alpha, "get_api_key", lambda: "CANARY-key")
        fetch = Mock(return_value=Mock(text='{"Information": "CANARY-key API rate limit exceeded. private-body"}'))
        monkeypatch.setattr(alpha, "get_scrubbed", fetch)
        def primary():
            return alpha._make_api_request("TIME_SERIES_DAILY", {})
        other = "yfinance"
    backup = Mock(return_value="backup")
    with _route(monkeypatch, {provider: primary, other: backup}):
        session = AuditSession.begin(run_dir=tmp_path / "run", descriptor={"ticker": "AAPL", "trade_date": "2024-03-15"},
                                     config={"results_dir": str(tmp_path), "app_retry_max_attempts": limit},
                                     stats_handler=StatsCallbackHandler())
        try:
            assert router.route_to_vendor("get_stock_data") == "backup"
        finally:
            facts = session.finish(status="success", final_state={"final_trade_decision": "Rating: Buy"})
    assert fetch.call_count == limit + 1 and backup.call_count == 1
    reliability = facts["reliability"]
    assert reliability["application_retry"]["attempts_used"] == limit
    assert reliability["technical_fallback_count"] == 1
    assert reliability["fallbacks"][0]["reason_category"] == "rate_limit"
    expected = [{"category": "rate_limit", "component": "data_router", "operation": "get_stock_data",
                 "count": 1 if provider == "yfinance" else limit + 1}]
    if provider == "yfinance" and limit:
        expected.append({"category": "rate_limit", "component": "data_router", "operation": "yahoo_read", "count": limit})
    assert reliability["errors"] == expected
    assert "CANARY" not in str(facts) and "private-body" not in str(facts)
