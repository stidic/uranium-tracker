from __future__ import annotations

import math

import pandas as pd
import pytest

from tests.conftest import series
from uranium_tracker.analytics.returns import (
    Window,
    align_prices,
    annualized_return,
    daily_returns,
    growth_of,
    slice_window,
    total_return,
)


def test_total_return_is_end_over_start_minus_one():
    assert total_return(series([100, 110, 99, 120])) == pytest.approx(0.20)


def test_total_return_ignores_missing_values_and_order():
    prices = series([100, float("nan"), 120]).iloc[::-1]
    assert total_return(prices) == pytest.approx(0.20)


def test_total_return_needs_two_observations():
    assert math.isnan(total_return(series([100])))
    assert math.isnan(total_return(series([])))


def test_annualized_return_two_years():
    # 100 -> 121 between 2021-01-01 and 2023-01-01 is 730 calendar days.
    prices = pd.Series([100.0, 121.0], index=pd.to_datetime(["2021-01-01", "2023-01-01"]))
    assert annualized_return(prices) == pytest.approx(1.21 ** (365.25 / 730) - 1)
    assert annualized_return(prices) == pytest.approx(0.10, abs=0.001)


def test_daily_returns_drop_first_row():
    returns = daily_returns(series([100, 110, 99]))
    assert list(returns.round(10)) == [0.1, -0.1]


def test_growth_of_rebases_to_100():
    rebased = growth_of(series([50, 55, 60]))
    assert list(rebased) == pytest.approx([100.0, 110.0, 120.0])


@pytest.mark.parametrize("label", ["1M", "3m", "10D", "2W", "5Y", "YTD", "max"])
def test_window_accepts_valid_labels(label):
    assert Window(label).label == label.upper()


@pytest.mark.parametrize("label", ["", "M1", "1Q", "abc", "1.5Y"])
def test_window_rejects_invalid_labels(label):
    with pytest.raises(ValueError, match="Invalid window"):
        Window(label)


def test_window_base_is_last_close_on_or_before_anchor():
    # Business days only. 2024-03-29 is a Friday; one month before is 2024-02-29,
    # a Thursday that is present, so that is the base.
    prices = pd.Series(range(100, 165), index=pd.bdate_range("2024-01-01", periods=65), dtype=float)
    window = slice_window(prices, "1M", pd.Timestamp("2024-03-29"))
    assert window.index[0] == pd.Timestamp("2024-02-29")
    assert window.index[-1] == pd.Timestamp("2024-03-29")

    # One month before Monday 2024-03-25 is Sunday 2024-02-25. The base falls
    # back to Friday 2024-02-23.
    window = slice_window(prices, "1M", pd.Timestamp("2024-03-25"))
    assert window.index[0] == pd.Timestamp("2024-02-23")


def test_window_longer_than_history_is_empty_not_truncated():
    prices = series([100, 101, 102])
    assert slice_window(prices, "1Y").empty
    assert math.isnan(total_return(slice_window(prices, "1Y")))


def test_ytd_uses_last_close_of_prior_year():
    prices = pd.Series(
        [90.0, 100.0, 105.0, 110.0],
        index=pd.to_datetime(["2023-12-28", "2023-12-29", "2024-01-02", "2024-02-01"]),
    )
    window = slice_window(prices, "YTD")
    assert window.index[0] == pd.Timestamp("2023-12-29")
    assert total_return(window) == pytest.approx(0.10)


def test_max_window_returns_everything_up_to_as_of():
    prices = series([100, 110, 99, 120])
    window = slice_window(prices, "MAX", pd.Timestamp("2024-01-03"))
    assert list(window) == [100.0, 110.0, 99.0]


def test_align_prices_keeps_only_shared_dates():
    a = series([1, 2, 3, 4])  # Jan 1..4
    b = series([10, 20, 30], start="2024-01-02")  # Jan 2..4
    b = b.drop(pd.Timestamp("2024-01-03"))
    aligned = align_prices({"A": a, "B": b})
    assert list(aligned.index) == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04")]
    assert list(aligned["A"]) == [2.0, 4.0]
