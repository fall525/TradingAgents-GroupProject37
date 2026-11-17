"""Safe HTTP failures must retain their recovery and audit classification."""

import json
import traceback
from types import SimpleNamespace
from urllib.parse import quote_plus

import pytest
import requests

from cli.audit import AuditSession
from tradingagents.dataflows import router
from tradingagents.dataflows.config import run_config
from tradingagents.dataflows.net import get_scrubbed
from tradingagents.dataflows.vendors.alpha_vantage import common
from tradingagents.reliability import (
    ErrorCategory,
    RecoveryBudget,
    classify_error,
    fallback_recording_scope,
    reliability_scope,
)

SECRET = "synthetic+credential/value="
CASES = [
    (400, ErrorCategory.INVALID_INPUT),
    (401, ErrorCategory.AUTHENTICATION),
    (403, ErrorCategory.AUTHENTICATION),
    (404, ErrorCategory.INVALID_INPUT),
    (408, ErrorCategory.TIMEOUT),
    (422, ErrorCategory.INVALID_INPUT),
    (429, ErrorCategory.RATE_LIMIT),
    (500, ErrorCategory.PROVIDER_UNAVAILABLE),
    (503, ErrorCategory.PROVIDER_UNAVAILABLE),
    (504, ErrorCategory.TIMEOUT),
]


def response(code, encoded=False):
    value = requests.Response()
    value.status_code = code
    credential = quote_plus(SECRET) if encoded else SECRET
    value.url = "https://example.invalid/?apikey=" + credential
    value._content = b"synthetic successful response"
    value.request = requests.Request("GET", value.url).prepare()
    return value


def call():
    return get_scrubbed("https://example.invalid", params={"apikey": SECRET},
                        timeout=1, secret=SECRET)


def assert_scrubbed(error):
    visible = "".join(traceback.format_exception(error))
    assert SECRET not in visible and quote_plus(SECRET) not in visible
    assert error.request is None and error.response is None
    assert error.__cause__ is None and error.__context__ is None


@pytest.mark.parametrize("code,category", CASES)
@pytest.mark.parametrize("encoded", [False, True])
def test_redaction_retains_http_category_without_unsafe_response(monkeypatch, code, category, encoded):
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response(code, encoded))
    with pytest.raises(requests.HTTPError) as caught:
        call()
    assert_scrubbed(caught.value)
    info = classify_error(caught.value, component="data_router", operation="get_stock_data")
    assert info.category is category
    assert info.retryable is (category in {
        ErrorCategory.TIMEOUT, ErrorCategory.RATE_LIMIT, ErrorCategory.PROVIDER_UNAVAILABLE,
    })


@pytest.mark.parametrize("status", [None, True, 503.0, "503", 99, 600])
def test_non_http_status_values_cannot_authorize_recovery(monkeypatch, status):
    error = requests.HTTPError("failure " + SECRET,
                               response=SimpleNamespace(status_code=status))

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(requests, "get", fail)
    with pytest.raises(requests.HTTPError) as caught:
        call()
    assert_scrubbed(caught.value)
    info = classify_error(caught.value, component="data_router", operation="get_stock_data")
    assert info.category is ErrorCategory.UNKNOWN
    assert not info.retryable


def route_fixture(monkeypatch, statuses):
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", SECRET)
    replies = iter(statuses)
    calls = {"primary": 0, "secondary": 0}

    def get(*args, **kwargs):
        calls["primary"] += 1
        return response(next(replies), encoded=True)

    def primary(*args, **kwargs):
        return common._make_api_request("TIME_SERIES_DAILY", {})

    def secondary(*args, **kwargs):
        calls["secondary"] += 1
        return "synthetic secondary result"

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setitem(router.VENDOR_METHODS, "get_stock_data",
                        {"alpha_vantage": primary, "yfinance": secondary})
    return calls


@pytest.mark.parametrize("code,category", [(429, "rate_limit"), (503, "provider_unavailable")])
def test_router_retries_redacted_transient_error_within_run_budget(monkeypatch, code, category):
    calls = route_fixture(monkeypatch, [code, 200])
    events, switches = [], []
    budget = RecoveryBudget(1)
    with (run_config({"data_vendors": {"core_stock_apis": "alpha_vantage,yfinance"}}),
          reliability_scope(budget, events.append), fallback_recording_scope(switches.append)):
        result = router.route_to_vendor("get_stock_data")
    assert result == "synthetic successful response"
    assert calls == {"primary": 2, "secondary": 0}
    assert budget.snapshot()["attempts_used"] == 1
    assert not switches
    assert [e["category"] for e in events if e["kind"] == "failure"] == [category]


@pytest.mark.parametrize("code,category", [(429, "rate_limit"), (503, "provider_unavailable")])
def test_router_exhaustion_switches_once_to_configured_vendor(monkeypatch, code, category):
    calls = route_fixture(monkeypatch, [code, code])
    events, switches = [], []
    budget = RecoveryBudget(1)
    with (run_config({"data_vendors": {"core_stock_apis": "alpha_vantage,yfinance"}}),
          reliability_scope(budget, events.append), fallback_recording_scope(switches.append)):
        result = router.route_to_vendor("get_stock_data")
    assert result == "synthetic secondary result"
    assert calls == {"primary": 2, "secondary": 1}
    assert budget.snapshot()["attempts_exhausted"]
    assert len(switches) == 1 and switches[0]["reason_category"] == category
    assert [e["category"] for e in events if e["kind"] == "failure"] == [category, category]


@pytest.mark.parametrize("code", [401, 403])
def test_router_authentication_is_terminal_with_correct_audit(monkeypatch, tmp_path, code):
    calls = route_fixture(monkeypatch, [code])
    config = {"data_vendors": {"core_stock_apis": "alpha_vantage,yfinance"},
              "results_dir": str(tmp_path), "app_retry_max_attempts": 2}
    session = AuditSession.begin(run_dir=tmp_path / "run", config=config,
                                 descriptor={"ticker": "TEST", "trade_date": "2024-01-02",
                                             "run_id": "redaction"}, stats_handler=object())
    caught = None
    try:
        with run_config(config), pytest.raises(requests.HTTPError) as error:
            router.route_to_vendor("get_stock_data")
        caught = error.value
        assert_scrubbed(caught)
        assert calls == {"primary": 1, "secondary": 0}
    finally:
        facts = session.finish(status="failed", error=caught)
    assert facts["reliability"]["technical_fallback_count"] == 0
    assert facts["reliability"]["application_retry"]["attempts_used"] == 0
    assert sum(e["count"] for e in facts["reliability"]["errors"]) == 2
    assert all(e["category"] == "authentication" for e in facts["reliability"]["errors"])
    stored = (tmp_path / "run/audit/run_audit.json").read_text()
    assert SECRET not in stored and quote_plus(SECRET) not in stored
    assert json.loads(stored) == facts
