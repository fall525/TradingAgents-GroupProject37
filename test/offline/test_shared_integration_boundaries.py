"""Regression cases for shared boundaries used by the five-stage pipeline."""

from urllib.parse import quote, quote_plus

import pandas as pd
import pytest
import requests
from pydantic import ValidationError

from tradingagents.agents.schemas import (
    PortfolioDecision,
    PortfolioRating,
    TraderAction,
    TraderProposal,
    render_pm_decision,
    render_trader_proposal,
)
from tradingagents.dataflows.config import run_config
from tradingagents.dataflows.errors import NoMarketDataError, VendorError
from tradingagents.dataflows.net import get_scrubbed
from tradingagents.dataflows.router import route_to_vendor
from tradingagents.dataflows.vendors import polymarket, sec_edgar
from tradingagents.dataflows.vendors.yahoo import market, ohlcv, snapshot
from tradingagents.llm_clients.azure_client import AzureOpenAIClient
from tradingagents.llm_clients.factory import build_llm_kwargs
from tradingagents.portfolio import PortfolioContext, Position
from tradingagents.reliability import ErrorCategory, classify_error


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf"), True])
def test_account_numbers_cannot_enter_context_as_nonfinite_or_boolean(number):
    with pytest.raises(ValidationError):
        PortfolioContext(cash=number)
    with pytest.raises(ValidationError):
        Position(ticker="AAPL", quantity=number)
    with pytest.raises(ValidationError):
        Position(ticker="AAPL", quantity=1, average_price=number)


def test_portfolio_alias_and_whitespace_match_the_analyzed_symbol():
    book = PortfolioContext(positions=[Position(ticker=" btcusd ", quantity=2)])
    assert book.position_in("BTC-USD") is book.positions[0]
    rendered = book.render("BTC-USD")
    assert "Current position in BTC-USD: 2 units" in rendered
    assert "No current position" not in rendered


def test_duplicate_canonical_positions_are_rejected_instead_of_selecting_the_first():
    with pytest.raises(ValidationError, match="one entry"):
        PortfolioContext(positions=[Position(ticker="BTCUSD", quantity=1),
                                    Position(ticker="BTC-USD", quantity=2)])


def test_absent_and_valid_zero_cash_remain_distinct():
    assert PortfolioContext(cash=None).fingerprint() != PortfolioContext(cash=0).fingerprint()


@pytest.mark.parametrize("number", [float("nan"), float("inf"), "NaN", "Infinity", True])
def test_optional_model_prices_never_render_nonfinite_or_boolean_levels(number):
    proposal = TraderProposal(action=TraderAction.BUY, reasoning="Supplied evidence",
                              entry_price=number, stop_loss=number)
    decision = PortfolioDecision(rating=PortfolioRating.BUY, executive_summary="Candidate",
                                 investment_thesis="Supplied evidence", price_target=number)
    assert proposal.entry_price is None and proposal.stop_loss is None
    assert decision.price_target is None
    assert "**Entry Price**: not provided" in render_trader_proposal(proposal)
    assert "**Price Target**: not provided" in render_pm_decision(decision)


def test_azure_receives_the_configured_output_limit(monkeypatch):
    monkeypatch.setattr("tradingagents.llm_clients.azure_client.NormalizedAzureChatOpenAI",
                        lambda **kwargs: kwargs)
    options = build_llm_kwargs({"llm_provider": "azure", "max_tokens": 73,
                                "llm_timeout_seconds": 5})
    configured = AzureOpenAIClient("local-deployment", **options).get_llm()
    assert configured["max_tokens"] == 73
    assert configured["timeout"] == 5


@pytest.mark.parametrize("encoded", [lambda value: value, quote, quote_plus,
                                     lambda value: quote_plus(value).replace("%2F", "%2f")])
def test_scrubbed_request_errors_remove_raw_and_encoded_secret(monkeypatch, encoded):
    secret = "synthetic+key/value="
    marker = encoded(secret)
    error = requests.Timeout("https://example.invalid/?apikey=" + marker)
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: _raise(error))
    with pytest.raises(requests.Timeout) as caught:
        get_scrubbed("https://example.invalid", params={"apikey": secret}, timeout=1, secret=secret)
    assert secret not in str(caught.value) and marker not in str(caught.value)
    assert "***" in str(caught.value)
    assert caught.value.request is None and caught.value.response is None


def _raise(error):
    raise error


def _prices(dates, closes):
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes,
                         "Close": closes, "Volume": [10] * len(closes)},
                        index=pd.to_datetime(dates))


def test_yahoo_price_rows_are_trimmed_to_both_requested_bounds(monkeypatch):
    frame = _prices(["2020-01-01", "2020-01-02", "2020-01-03"], [1.0, 2.0, 3.0])
    monkeypatch.setattr(market, "yf_retry", lambda operation: frame)
    rendered = market.get_YFin_data_online("AAPL", "2020-01-02", "2020-01-02")
    assert "2020-01-01" not in rendered and "2020-01-03" not in rendered
    assert "2020-01-02" in rendered and "Total records: 1" in rendered


def test_yahoo_empty_in_range_response_is_not_a_successful_price_table(monkeypatch):
    monkeypatch.setattr(market, "yf_retry",
                        lambda operation: _prices(["2020-01-03"], [1.0]))
    with pytest.raises(NoMarketDataError):
        market.get_YFin_data_online("AAPL", "2020-01-02", "2020-01-02")


def test_yahoo_window_includes_the_whole_requested_local_day(monkeypatch):
    frame = _prices(["2020-01-02 16:00", "2020-01-03 00:01"], [2.0, 3.0])
    monkeypatch.setattr(market, "yf_retry", lambda operation: frame)
    rendered = market.get_YFin_data_online("AAPL", "2020-01-02", "2020-01-02")
    assert "2020-01-02 16:00" in rendered
    assert "2020-01-03" not in rendered


@pytest.mark.parametrize("number", [float("inf"), float("-inf"), float("nan")])
def test_nonfinite_price_cannot_become_a_verified_snapshot(monkeypatch, number):
    frame = _prices(["2020-01-02"], [number]).reset_index().rename(columns={"index": "Date"})
    monkeypatch.setattr(snapshot, "load_ohlcv", lambda *args, **kwargs: frame)
    with pytest.raises(NoMarketDataError):
        snapshot.build_verified_market_snapshot("AAPL", "2020-01-02", indicators=["rsi"])


def test_ohlcv_cleaner_marks_infinite_cells_as_unavailable():
    frame = _prices(["2020-01-02"], [float("inf")]).reset_index()
    cleaned = ohlcv._clean_dataframe(frame)
    assert pd.isna(cleaned.loc[0, "Close"])


def test_unknown_indicator_failure_is_terminal_and_does_not_repeat_the_read(monkeypatch):
    error = RuntimeError("synthetic indicator failure")
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise error

    monkeypatch.setattr(market, "load_ohlcv", fail)
    with pytest.raises(VendorError) as caught:
        market.get_stock_stats_indicators_window("AAPL", "rsi", "2020-01-02", 2)
    assert caught.value.__cause__ is error
    assert len(calls) == 1
    assert classify_error(caught.value, component="data_router", operation="get_indicators").category == ErrorCategory.UNKNOWN


def test_unknown_single_indicator_failure_is_not_reclassified_as_no_data(monkeypatch):
    error = RuntimeError("synthetic indicator failure")
    monkeypatch.setattr(market, "get_stock_stats", lambda *args: _raise(error))
    with pytest.raises(VendorError) as caught:
        market.get_stockstats_indicator("AAPL", "rsi", "2020-01-02")
    assert not isinstance(caught.value, NoMarketDataError)
    assert caught.value.__cause__ is error


@pytest.mark.parametrize("status", [401, 403])
def test_public_vendor_authorization_failure_keeps_its_status_and_identity(monkeypatch, status):
    response = requests.Response()
    response.status_code = status
    error = requests.HTTPError("synthetic authorization failure", response=response)
    monkeypatch.setattr(polymarket, "_request", lambda *args, **kwargs: _raise(error))
    with run_config({"data_vendors": {"prediction_markets": "polymarket"}}), pytest.raises(requests.HTTPError) as caught:
        route_to_vendor("get_prediction_markets", "local topic")
    assert caught.value is error
    monkeypatch.setattr(sec_edgar.requests, "get", lambda *args, **kwargs: _raise(error))
    with pytest.raises(requests.HTTPError) as caught:
        sec_edgar._fetch_json("https://example.invalid")
    assert caught.value is error
    assert classify_error(error, component="data_router", operation="read").category == ErrorCategory.AUTHENTICATION
