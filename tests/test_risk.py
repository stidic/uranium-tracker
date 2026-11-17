from __future__ import annotations

import math

import pandas as pd
import pytest

from tests.conftest import series
from uranium_tracker.analytics.risk import (
    annualized_volatility,
    correlation_matrix,
    drawdown_series,
    max_drawdown,
)


def test_volatility_hand_computed():
    # Returns are +10% and -10%: mean 0, sample variance (0.01 + 0.01) / 1 = 0.02.
    expected = math.sqrt(0.02) * math.sqrt(252)
    assert annualized_volatility(series([100, 110, 99])) == pytest.approx(expected)


def test_volatility_of_constant_growth_is_zero():
    prices = series([100 * 1.01**i for i in range(10)])
    assert annualized_volatility(prices) == pytest.approx(0.0, abs=1e-12)


def test_volatility_needs_two_returns():
    assert math.isnan(annualized_volatility(series([100, 110])))


def test_drawdown_series_values():
    drawdowns = drawdown_series(series([100, 110, 99, 120]))
    assert list(drawdowns) == pytest.approx([0.0, 0.0, -0.10, 0.0])


def test_max_drawdown_depth_and_dates():
    result = max_drawdown(series([100, 110, 99, 120]))
    assert result.depth == pytest.approx(-0.10)
    assert result.peak_date == pd.Timestamp("2024-01-02")
    assert result.trough_date == pd.Timestamp("2024-01-03")


def test_max_drawdown_picks_deepest_of_several():
    # 100 -> 80 is -20%. 120 -> 60 is -50%.
    result = max_drawdown(series([100, 80, 120, 90, 60, 100]))
    assert result.depth == pytest.approx(-0.50)
    assert result.peak_date == pd.Timestamp("2024-01-03")
    assert result.trough_date == pd.Timestamp("2024-01-05")


def test_max_drawdown_of_rising_series_is_zero():
    result = max_drawdown(series([1, 2, 3]))
    assert result.depth == 0.0
    assert result.peak_date is None
    assert result.trough_date is None


def test_correlation_of_identical_and_opposite_moves():
    up_down = series([100, 110, 99, 108.9])  # +10%, -10%, +10%
    scaled = up_down * 3  # same returns
    opposite = series([100, 90, 99, 89.1])  # -10%, +10%, -10%
    matrix = correlation_matrix({"A": up_down, "B": scaled, "C": opposite})
    assert matrix.loc["A", "B"] == pytest.approx(1.0)
    assert matrix.loc["A", "C"] == pytest.approx(-1.0)
    assert matrix.loc["A", "A"] == pytest.approx(1.0)


def test_correlation_uses_only_shared_dates():
    a = series([100, 110, 99, 108.9, 120])
    b = (a * 2).drop(pd.Timestamp("2024-01-03"))
    # On shared dates both series have identical returns, so correlation is 1
    # even though A has an extra observation in between.
    matrix = correlation_matrix({"A": a, "B": b})
    assert matrix.loc["A", "B"] == pytest.approx(1.0)
