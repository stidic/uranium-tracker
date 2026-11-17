"""Assemble analytics into the tables the CLI and the HTML report display."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from uranium_tracker.analytics import overlap as overlap_mod
from uranium_tracker.analytics import premium as premium_mod
from uranium_tracker.analytics.returns import (
    Window,
    align_prices,
    annualized_return,
    slice_window,
    total_return,
)
from uranium_tracker.analytics.risk import annualized_volatility, correlation_matrix, max_drawdown
from uranium_tracker.data.store import LocalStore
from uranium_tracker.instruments import get_instrument

DEFAULT_WINDOWS: tuple[str, ...] = ("1M", "3M", "6M", "YTD", "1Y", "MAX")


def load_adjusted_prices(store: LocalStore, symbols: Sequence[str]) -> dict[str, pd.Series]:
    """Adjusted close series for each symbol, keyed by symbol."""
    return {s.upper(): store.load_prices(s)["adj_close"].rename(s.upper()) for s in symbols}


def common_as_of(prices: Mapping[str, pd.Series]) -> pd.Timestamp:
    """Latest date on which every series has an observation."""
    aligned = align_prices(dict(prices))
    if aligned.empty:
        raise ValueError("The selected symbols have no dates in common.")
    return aligned.index[-1]


def returns_table(
    prices: Mapping[str, pd.Series], windows: Sequence[str], as_of: pd.Timestamp
) -> pd.DataFrame:
    """Total return per symbol (rows) and window (columns). NaN where history is too short."""
    table = {
        window: {
            symbol: total_return(slice_window(series, Window(window), as_of))
            for symbol, series in prices.items()
        }
        for window in windows
    }
    return pd.DataFrame(table, index=list(prices))


def risk_table(prices: Mapping[str, pd.Series], window: str, as_of: pd.Timestamp) -> pd.DataFrame:
    """Return, annualized return, volatility and max drawdown over one window."""
    rows = {}
    for symbol, series in prices.items():
        sliced = slice_window(series, Window(window), as_of)
        drawdown = max_drawdown(sliced)
        rows[symbol] = {
            "start": sliced.index[0] if len(sliced) else pd.NaT,
            "total_return": total_return(sliced),
            "annualized_return": annualized_return(sliced),
            "volatility": annualized_volatility(sliced),
            "max_drawdown": drawdown.depth,
            "peak": drawdown.peak_date if drawdown.peak_date is not None else pd.NaT,
            "trough": drawdown.trough_date if drawdown.trough_date is not None else pd.NaT,
        }
    return pd.DataFrame.from_dict(rows, orient="index")


def windowed_prices(
    prices: Mapping[str, pd.Series], window: str, as_of: pd.Timestamp
) -> dict[str, pd.Series]:
    """Each series cut to the window. Series too short for the window are left out."""
    sliced = {s: slice_window(p, Window(window), as_of) for s, p in prices.items()}
    return {s: p for s, p in sliced.items() if len(p) >= 2}


def window_correlation(
    prices: Mapping[str, pd.Series], window: str, as_of: pd.Timestamp
) -> pd.DataFrame:
    return correlation_matrix(windowed_prices(prices, window, as_of))


@dataclass(frozen=True)
class OverlapResult:
    funds: tuple[str, ...]
    as_of: dict[str, date]
    counts: dict[str, int]
    matrix: pd.DataFrame
    pairs: list[overlap_mod.PairOverlap]
    common: pd.DataFrame
    unique: dict[str, pd.DataFrame]
    normalized: bool


def build_overlap(
    store: LocalStore, funds: Sequence[str], *, top: int = 5, normalize: bool = False
) -> OverlapResult:
    """Load holdings for each fund and compute every overlap view."""
    if len(funds) < 2:
        raise ValueError("Overlap needs at least two funds.")
    aliases = store.load_aliases()
    frames: dict[str, pd.DataFrame] = {}
    as_of: dict[str, date] = {}
    for fund in funds:
        frame, day = store.load_holdings(fund)
        frames[fund.upper()] = overlap_mod.assign_keys(frame, aliases)
        as_of[fund.upper()] = day
    labels = list(frames)
    pairs = [
        overlap_mod.pair_overlap(a, frames[a], b, frames[b], normalize=normalize)
        for i, a in enumerate(labels)
        for b in labels[i + 1 :]
    ]
    return OverlapResult(
        funds=tuple(labels),
        as_of=as_of,
        counts={f: int((~frames[f]["is_cash"]).sum()) for f in labels},
        matrix=overlap_mod.overlap_matrix(frames, normalize=normalize),
        pairs=pairs,
        common=overlap_mod.common_holdings(frames, normalize=normalize),
        unique=overlap_mod.unique_holdings(frames, top=top, normalize=normalize),
        normalized=normalize,
    )


@dataclass(frozen=True)
class PremiumResult:
    symbol: str
    currency: str
    history: pd.DataFrame  # columns: price, nav, premium
    summary: premium_mod.PremiumSummary


def build_premium(store: LocalStore, symbol: str = "SRUUF") -> PremiumResult:
    """Premium/discount history for one listing of the trust.

    The NAV series is taken in the listing's own currency, so a USD price is
    never compared with a CAD NAV.
    """
    instrument = get_instrument(symbol)
    if instrument.kind != "physical_trust":
        raise ValueError(f"{instrument.symbol} is not a listing of the physical trust.")
    price = store.load_prices(instrument.symbol)["close"]
    nav = store.load_nav(instrument.currency)
    history = premium_mod.premium_discount(price, nav)
    if history.empty:
        raise ValueError("Price and NAV histories have no dates in common.")
    return PremiumResult(
        symbol=instrument.symbol,
        currency=instrument.currency,
        history=history,
        summary=premium_mod.summarize_premium(history["premium"]),
    )
