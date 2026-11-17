"""Only usable finite prices may settle a decision and feed later memory."""

from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_series_equal

from tradingagents.memory import settlement
from tradingagents.memory.log import TradingMemoryLog

DATE = "2024-01-02"
BAD_PRICES = [float("inf"), float("-inf"), float("nan"), 0.0, -1.0]


def series(values):
    return pd.Series(values, index=pd.bdate_range(DATE, periods=len(values)))


def sources(monkeypatch, stock, benchmark):
    monkeypatch.setattr(settlement, "get_closes",
                        lambda symbol, start, end: (stock if symbol == "TEST" else benchmark).copy())


def memory(tmp_path):
    log = TradingMemoryLog({"memory_log_path": str(tmp_path / "memory.md")})
    log.store_decision("TEST", DATE, "**Rating**: Buy\nA synthetic decision.")
    calls = []

    def reflect(**kwargs):
        calls.append(kwargs)
        return "Synthetic reflection on the measured return."

    return log, SimpleNamespace(reflect_on_final_decision=reflect), calls


def test_daily_price_filter_rejects_infinite_values_without_mutating_source():
    prices = series([100.0, float("inf"), float("-inf"), float("nan"), 0.0, -1.0, 101.0])
    original = prices.copy()
    result = settlement._by_day(prices)
    assert result.tolist() == [100.0, 101.0]
    assert_series_equal(prices, original)


@pytest.mark.parametrize("price", BAD_PRICES)
@pytest.mark.parametrize("position", [0, 5], ids=["entry", "exit"])
def test_invalid_stock_price_leaves_window_pending_without_reflection(
    monkeypatch, tmp_path, price, position,
):
    stock = series([100.0, 101.0, 102.0, 103.0, 104.0, 105.0])
    stock.iloc[position] = price
    sources(monkeypatch, stock, series([100.0] * 6))
    assert settlement.fetch_returns("TEST", DATE, 5) == (None, None, None, None)
    log, reflector, calls = memory(tmp_path)
    result = settlement.settle_pending("TEST", log, reflector, {"holding_period_days": 5})
    assert not result.settled and not result.failed
    assert len(log.get_pending_entries()) == 1
    assert not calls and log.get_past_context("TEST") == ""


@pytest.mark.parametrize("price", BAD_PRICES)
@pytest.mark.parametrize("position", [0, 5], ids=["entry", "exit"])
def test_invalid_benchmark_boundary_cannot_settle_or_create_memory(
    monkeypatch, tmp_path, price, position,
):
    benchmark = series([100.0] * 6)
    benchmark.iloc[position] = price
    sources(monkeypatch, series([100.0, 101.0, 102.0, 103.0, 104.0, 105.0]), benchmark)
    assert settlement.fetch_returns("TEST", DATE, 5) == (None, None, None, None)
    log, reflector, calls = memory(tmp_path)
    result = settlement.settle_pending("TEST", log, reflector, {"holding_period_days": 5})
    assert not result.settled
    assert len(log.get_pending_entries()) == 1
    assert not calls and log.get_past_context("TEST") == ""


@pytest.mark.parametrize("overflow_source", ["stock", "benchmark"])
def test_finite_inputs_with_overflowing_return_remain_pending(
    monkeypatch, tmp_path, overflow_source,
):
    huge_change = series([1e-308, 1.0, 1.0, 1.0, 1.0, 1e308])
    stock = huge_change if overflow_source == "stock" else series([100.0] * 6)
    benchmark = huge_change if overflow_source == "benchmark" else series([100.0] * 6)
    sources(monkeypatch, stock, benchmark)
    log, reflector, calls = memory(tmp_path)
    with np.errstate(over="ignore", invalid="ignore"):
        with pytest.raises(ValueError, match="nonfinite returns"):
            settlement.fetch_returns("TEST", DATE, 5)
        result = settlement.settle_pending("TEST", log, reflector, {"holding_period_days": 5})
    assert not result.settled
    assert len(result.failed) == 1 and "nonfinite returns" in result.failed[0][2]
    assert len(log.get_pending_entries()) == 1
    assert not calls and log.get_past_context("TEST") == ""


def test_valid_window_still_settles_with_finite_recorded_context(monkeypatch, tmp_path):
    sources(monkeypatch, series([100.0, 101.0, 102.0, 103.0, 104.0, 105.0]),
            series([100.0] * 6))
    log, reflector, calls = memory(tmp_path)
    result = settlement.settle_pending("TEST", log, reflector, {"holding_period_days": 5})
    assert result.settled == [("TEST", DATE)] and not result.failed
    assert not log.get_pending_entries() and len(calls) == 1
    assert calls[0]["raw_return"] == pytest.approx(0.05)
    assert calls[0]["alpha_return"] == pytest.approx(0.05)
    context = log.get_past_context("TEST")
    assert "+5.0%" in context and "Synthetic reflection" in context
    assert "inf%" not in context and "nan%" not in context


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan"), True, "0.05", None,
                                 1e307, -1e307,
                                 Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"),
                                 Decimal("-Infinity"), Decimal("1e307"),
                                 pytest.param(10 ** 1000, id="unrepresentable_integer")])
@pytest.mark.parametrize("field", ["raw_return", "alpha_return"])
def test_public_single_write_rejects_invalid_return_without_changing_log(tmp_path, bad, field):
    log, _, _ = memory(tmp_path)
    path = tmp_path / "memory.md"
    before = path.read_bytes()
    values = {"raw_return": 0.05, "alpha_return": 0.02}
    values[field] = bad
    with pytest.raises(ValueError, match="finite real numbers"):
        log.update_with_outcome("TEST", DATE, **values, holding_days=5,
                                reflection="Synthetic result.")
    assert path.read_bytes() == before
    assert len(log.get_pending_entries()) == 1
    assert log.get_past_context("TEST") == ""


@pytest.mark.parametrize("field", ["raw_return", "alpha_return"])
@pytest.mark.parametrize("bad", [float("inf"), 1e307, -1e307,
                                 Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"),
                                 Decimal("-Infinity"), Decimal("1e307"),
                                 pytest.param(10 ** 1000, id="unrepresentable_integer")])
def test_batch_validates_all_returns_before_settling_any_entry(tmp_path, field, bad):
    log, _, _ = memory(tmp_path)
    log.store_decision("SECOND", DATE, "**Rating**: Hold")
    path = tmp_path / "memory.md"
    before = path.read_bytes()
    valid = {"ticker": "TEST", "trade_date": DATE, "raw_return": 0.05,
             "alpha_return": 0.02, "holding_days": 5, "reflection": "Synthetic result."}
    invalid = {**valid, "ticker": "SECOND", field: bad}
    with pytest.raises(ValueError, match="finite real numbers"):
        log.batch_update_with_outcomes([valid, invalid])
    assert path.read_bytes() == before
    assert len(log.get_pending_entries()) == 2
    assert log.get_past_context("TEST") == ""


def test_public_writers_preserve_valid_zero_and_negative_returns(tmp_path):
    log, _, _ = memory(tmp_path)
    assert log.update_with_outcome("TEST", DATE, 0.0, -0.02, 5, "Synthetic zero outcome.")
    log.store_decision("SECOND", DATE, "**Rating**: Hold")
    log.batch_update_with_outcomes([{"ticker": "SECOND", "trade_date": DATE,
                                    "raw_return": -0.03, "alpha_return": 0.0,
                                    "holding_days": 5, "reflection": "Synthetic negative outcome."}])
    assert not log.get_pending_entries()
    entries = log.load_entries()
    assert entries[0]["raw"] == "+0.0%" and entries[0]["alpha"] == "-2.0%"
    assert entries[1]["raw"] == "-3.0%" and entries[1]["alpha"] == "+0.0%"


def write_legacy(tmp_path, raw, alpha, resolved=False):
    suffix = " | resolved:2024-01-09" if resolved else ""
    text = (f"[{DATE} | TEST | Buy | {raw} | {alpha} | 5d{suffix}]\n\n"
            "DECISION:\nLegacy decision.\n\nREFLECTION:\nLegacy reflection.\n\n"
            "<!-- ENTRY_END -->\n\n")
    path = tmp_path / "memory.md"
    path.write_text(text)
    return TradingMemoryLog({"memory_log_path": str(path)}), path


@pytest.mark.parametrize("raw,alpha", [("+inf%", "+2.0%"), ("+5.0%", "-inf%"),
                                      ("nan%", "+2.0%"), ("+5.0%", "NaN%"),
                                      ("unknown", "+2.0%"), ("+5.0%", "n/a"),
                                      ("1e309%", "+2.0%")])
def test_legacy_invalid_return_remains_visible_without_entering_context(tmp_path, raw, alpha):
    log, path = write_legacy(tmp_path, raw, alpha)
    before = path.read_bytes()
    assert len(log.load_entries()) == 1
    assert not log.get_pending_entries()
    assert log.get_past_context("TEST") == ""
    assert path.read_bytes() == before


@pytest.mark.parametrize("raw,alpha", [("+5%", "-2%"), ("+5.0%", "+0.0%")])
@pytest.mark.parametrize("resolved", [False, True])
def test_valid_legacy_format_and_known_by_filter_are_preserved(tmp_path, raw, alpha, resolved):
    log, path = write_legacy(tmp_path, raw, alpha, resolved)
    before = path.read_bytes()
    assert "Legacy reflection." in log.get_past_context("TEST")
    assert log.get_past_context("TEST", as_of="2024-01-08") == ""
    after = log.get_past_context("TEST", as_of="2024-01-10")
    assert bool(after) is resolved
    assert path.read_bytes() == before


@pytest.mark.parametrize("overflow_source", ["stock", "benchmark"])
def test_finite_return_with_nonfinite_percentage_never_reaches_reflection(
    monkeypatch, tmp_path, overflow_source,
):
    assert format(1e307, "+.1%") == "+inf%"
    large_change = series([10.0, 10.0, 10.0, 10.0, 10.0, 1e308])
    stock = large_change if overflow_source == "stock" else series([100.0] * 6)
    benchmark = large_change if overflow_source == "benchmark" else series([100.0] * 6)
    sources(monkeypatch, stock, benchmark)
    log, reflector, calls = memory(tmp_path)
    with pytest.raises(ValueError, match="nonfinite returns or percentages"):
        settlement.fetch_returns("TEST", DATE, 5)
    result = settlement.settle_pending("TEST", log, reflector, {"holding_period_days": 5})
    assert not result.settled and len(result.failed) == 1
    assert len(log.get_pending_entries()) == 1
    assert not calls and log.get_past_context("TEST") == ""
