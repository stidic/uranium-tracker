from __future__ import annotations

import pandas as pd
import pytest

from tests.conftest import series
from uranium_tracker.analytics.premium import premium_discount, summarize_premium


def test_premium_is_price_over_nav_minus_one():
    history = premium_discount(series([9, 10, 11]), series([10, 10, 10]))
    assert list(history["premium"]) == pytest.approx([-0.10, 0.0, 0.10])
    assert list(history.columns) == ["price", "nav", "premium"]


def test_only_dates_with_both_values_are_used():
    price = series([9, 10, 11, 12])  # Jan 1..4
    nav = pd.Series(
        [10.0, 10.0, 20.0], index=pd.to_datetime(["2024-01-01", "2024-01-03", "2024-01-09"])
    )
    history = premium_discount(price, nav)
    assert list(history.index) == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-03")]
    assert list(history["premium"]) == pytest.approx([-0.10, 0.10])


def test_non_positive_nav_is_rejected():
    with pytest.raises(ValueError, match="positive"):
        premium_discount(series([9, 10]), series([10, 0]))


def test_summary_hand_computed():
    # Premiums: -10%, 0%, +10%. Mean 0, sample standard deviation 0.10.
    history = premium_discount(series([9, 10, 11]), series([10, 10, 10]))
    summary = summarize_premium(history["premium"])
    assert summary.observations == 3
    assert summary.latest == pytest.approx(0.10)
    assert summary.mean == pytest.approx(0.0)
    assert summary.median == pytest.approx(0.0)
    assert summary.minimum == pytest.approx(-0.10)
    assert summary.minimum_date == pd.Timestamp("2024-01-01")
    assert summary.maximum == pytest.approx(0.10)
    assert summary.maximum_date == pd.Timestamp("2024-01-03")
    assert summary.share_of_days_at_discount == pytest.approx(1 / 3)
    assert summary.latest_z_score == pytest.approx(1.0)
    assert summary.latest_percentile == pytest.approx(100.0)


def test_summary_of_empty_series_raises():
    with pytest.raises(ValueError, match="No overlapping"):
        summarize_premium(pd.Series(dtype=float))
