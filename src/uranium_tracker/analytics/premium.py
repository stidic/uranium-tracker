"""Premium or discount of a closed-end trust's market price to its NAV per unit."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def premium_discount(price: pd.Series, nav_per_unit: pd.Series) -> pd.DataFrame:
    """Premium/discount on each date that has both a price and a NAV.

    ``premium = price / nav - 1``. Positive is a premium, negative a discount.
    Use the unadjusted close and a NAV in the same currency as the price. Dates
    present in only one series are dropped; no values are forward-filled.

    Returns a frame with columns ``price``, ``nav`` and ``premium``.
    """
    frame = pd.concat({"price": price, "nav": nav_per_unit}, axis=1, join="inner").dropna()
    frame = frame.sort_index()
    if (frame["nav"] <= 0).any():
        raise ValueError("NAV per unit must be positive on every date.")
    frame["premium"] = frame["price"] / frame["nav"] - 1.0
    return frame


@dataclass(frozen=True)
class PremiumSummary:
    """Descriptive statistics of a premium/discount history."""

    observations: int
    start: pd.Timestamp
    end: pd.Timestamp
    latest: float
    mean: float
    median: float
    minimum: float
    minimum_date: pd.Timestamp
    maximum: float
    maximum_date: pd.Timestamp
    share_of_days_at_discount: float
    latest_z_score: float
    latest_percentile: float


def summarize_premium(premium: pd.Series) -> PremiumSummary:
    """Summarize a premium series produced by :func:`premium_discount`.

    ``latest_z_score`` is ``(latest - mean) / sample standard deviation`` over the
    whole series. ``latest_percentile`` is the share of observations less than or
    equal to the latest one, in percent.
    """
    series = premium.dropna()
    if series.empty:
        raise ValueError("No overlapping price and NAV observations.")
    latest = float(series.iloc[-1])
    std = float(series.std(ddof=1)) if len(series) > 1 else float("nan")
    z_score = (latest - float(series.mean())) / std if std and np.isfinite(std) else float("nan")
    return PremiumSummary(
        observations=len(series),
        start=series.index[0],
        end=series.index[-1],
        latest=latest,
        mean=float(series.mean()),
        median=float(series.median()),
        minimum=float(series.min()),
        minimum_date=series.idxmin(),
        maximum=float(series.max()),
        maximum_date=series.idxmax(),
        share_of_days_at_discount=float((series < 0).mean()),
        latest_z_score=z_score,
        latest_percentile=float((series <= latest).mean() * 100.0),
    )
