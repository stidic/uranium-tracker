"""Risk measures: volatility, drawdown, correlation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from uranium_tracker.analytics.returns import TRADING_DAYS_PER_YEAR, align_prices, daily_returns


@dataclass(frozen=True)
class Drawdown:
    """The deepest peak-to-trough decline in a price series."""

    depth: float  # negative number, e.g. -0.25 for a 25% decline; 0.0 if never below a peak
    peak_date: pd.Timestamp | None
    trough_date: pd.Timestamp | None


def annualized_volatility(
    prices: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Sample standard deviation of simple daily returns, scaled by sqrt(periods)."""
    returns = daily_returns(prices.dropna())
    if len(returns) < 2:
        return float("nan")
    return float(returns.std(ddof=1) * np.sqrt(periods_per_year))


def drawdown_series(prices: pd.Series) -> pd.Series:
    """Decline from the running maximum at each date: ``P_t / max(P_0..P_t) - 1``."""
    series = prices.dropna()
    return series / series.cummax() - 1.0


def max_drawdown(prices: pd.Series) -> Drawdown:
    """Deepest value of :func:`drawdown_series`, with the peak and trough dates."""
    series = prices.dropna()
    if series.empty:
        return Drawdown(float("nan"), None, None)
    drawdowns = drawdown_series(series)
    trough_date = drawdowns.idxmin()
    depth = float(drawdowns.loc[trough_date])
    if depth == 0.0:
        return Drawdown(0.0, None, None)
    peak_date = series.loc[:trough_date].idxmax()
    return Drawdown(depth, peak_date, trough_date)


def correlation_matrix(prices: dict[str, pd.Series]) -> pd.DataFrame:
    """Pearson correlation of simple daily returns over dates common to all series."""
    aligned = align_prices(prices)
    returns = daily_returns(aligned)
    if len(returns) < 2:
        cols = list(prices)
        return pd.DataFrame(np.nan, index=cols, columns=cols)
    return returns.corr(method="pearson")
