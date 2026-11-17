"""Return calculations over price series.

All functions take a ``pd.Series`` of prices indexed by a sorted
``DatetimeIndex``. For total return, pass a series adjusted for distributions
and splits (the ``adj_close`` column in the local store).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

TRADING_DAYS_PER_YEAR = 252

_WINDOW_RE = re.compile(r"^(\d+)([DWMY])$")


@dataclass(frozen=True)
class Window:
    """A lookback window such as ``1M``, ``6M``, ``1Y``, ``YTD`` or ``MAX``."""

    label: str

    def __post_init__(self) -> None:
        label = self.label.strip().upper()
        if label not in {"YTD", "MAX"} and not _WINDOW_RE.match(label):
            raise ValueError(
                f"Invalid window {self.label!r}. Use forms like 5D, 2W, 3M, 1Y, YTD or MAX."
            )
        object.__setattr__(self, "label", label)

    def anchor_date(self, as_of: pd.Timestamp) -> pd.Timestamp | None:
        """Calendar date the window starts from. ``None`` means "first observation"."""
        if self.label == "MAX":
            return None
        if self.label == "YTD":
            # Base is the last close of the prior year.
            return pd.Timestamp(year=as_of.year - 1, month=12, day=31)
        match = _WINDOW_RE.match(self.label)
        assert match is not None  # validated in __post_init__
        count, unit = int(match.group(1)), match.group(2)
        offset = {
            "D": pd.DateOffset(days=count),
            "W": pd.DateOffset(weeks=count),
            "M": pd.DateOffset(months=count),
            "Y": pd.DateOffset(years=count),
        }[unit]
        return as_of - offset


def _clean(prices: pd.Series) -> pd.Series:
    series = prices.dropna()
    if not series.index.is_monotonic_increasing:
        series = series.sort_index()
    return series


def slice_window(
    prices: pd.Series, window: Window | str, as_of: pd.Timestamp | None = None
) -> pd.Series:
    """Return the prices that make up a window, including the base observation.

    The base is the last observation on or before the window's anchor date, so a
    1M window ending on a Monday still starts from a real close when the anchor
    falls on a weekend. If the series does not reach back to the anchor date the
    result is empty: a short history is reported as missing, not silently
    truncated into a shorter window.
    """
    window = Window(window) if isinstance(window, str) else window
    series = _clean(prices)
    if as_of is not None:
        series = series.loc[: pd.Timestamp(as_of)]
    if series.empty:
        return series
    end = series.index[-1]
    anchor = window.anchor_date(end if as_of is None else pd.Timestamp(as_of))
    if anchor is None:
        return series
    base_candidates = series.loc[:anchor]
    if base_candidates.empty:
        return series.iloc[0:0]
    return series.loc[base_candidates.index[-1] :]


def total_return(prices: pd.Series) -> float:
    """Simple return from the first to the last observation: ``P_end / P_start - 1``."""
    series = _clean(prices)
    if len(series) < 2:
        return float("nan")
    return float(series.iloc[-1] / series.iloc[0] - 1.0)


def annualized_return(prices: pd.Series) -> float:
    """Compound annual growth rate using actual calendar days (365.25 per year)."""
    series = _clean(prices)
    if len(series) < 2:
        return float("nan")
    days = (series.index[-1] - series.index[0]).days
    if days <= 0:
        return float("nan")
    growth = series.iloc[-1] / series.iloc[0]
    return float(growth ** (365.25 / days) - 1.0)


def daily_returns(prices: pd.Series | pd.DataFrame) -> pd.Series | pd.DataFrame:
    """Simple period-over-period returns, first row dropped."""
    return prices.pct_change(fill_method=None).iloc[1:]


def growth_of(prices: pd.Series | pd.DataFrame, base: float = 100.0) -> pd.Series | pd.DataFrame:
    """Rebase prices so the first row equals ``base``."""
    return prices / prices.iloc[0] * base


def align_prices(prices: dict[str, pd.Series]) -> pd.DataFrame:
    """Join several price series on the dates they all have in common.

    Instruments on different exchanges have different holiday calendars. Using
    only shared dates means every row-to-row return covers the same interval for
    every column, which correlation requires.
    """
    frame = pd.concat({k: _clean(v) for k, v in prices.items()}, axis=1, join="inner")
    return frame.dropna(how="any")
