"""Matplotlib charts. Each function returns a Figure; nothing is shown or saved here."""

from __future__ import annotations

import io
from collections.abc import Mapping

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from uranium_tracker.analytics.returns import align_prices, growth_of
from uranium_tracker.analytics.risk import drawdown_series

INK = "#111111"
MUTED = "#6b6b6b"
GRID = "#e4e4e4"
# Fixed series order. Colors follow the symbol's position, so a chart of fewer
# symbols keeps the same color for each one that remains.
SERIES_COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#6250d6", "#e87ba4")
NAV_COLOR = "#6b6b6b"

_FIGSIZE = (9.0, 4.2)
_DPI = 160


def _new_axes() -> tuple[Figure, Axes]:
    fig, ax = plt.subplots(figsize=_FIGSIZE, dpi=_DPI)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK)
        ax.spines[side].set_linewidth(0.8)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelsize=8.5, length=3)
    locator = mdates.AutoDateLocator(minticks=4, maxticks=9)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    return fig, ax


def _title(ax: Axes, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold", color=INK, pad=22)
    ax.text(0.0, 1.035, subtitle, transform=ax.transAxes, fontsize=8.5, color=MUTED, va="bottom")


def _label_line_ends(ax: Axes, ends: dict[str, tuple[float, str]], x: pd.Timestamp) -> None:
    """Write each series name to the right of its last point, nudged apart if they collide."""
    low, high = ax.get_ylim()
    min_gap = (high - low) * 0.055
    placed: list[tuple[str, float, float]] = []
    for name, (y, _color) in sorted(ends.items(), key=lambda item: item[1][0]):
        y_text = y if not placed else max(y, placed[-1][2] + min_gap)
        placed.append((name, y, y_text))
    for name, _y, y_text in placed:
        ax.annotate(
            name,
            xy=(x, y_text),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=8.5,
            fontweight="bold",
            color=INK,
            va="center",
            annotation_clip=False,
        )


def _legend(ax: Axes, columns: int) -> None:
    """Legend in the band above the plot, right-aligned, so it never covers data."""
    ax.legend(
        loc="lower right",
        bbox_to_anchor=(1.0, 1.01),
        ncols=columns,
        frameon=False,
        fontsize=8.5,
        handlelength=1.4,
        columnspacing=1.4,
        borderaxespad=0.0,
        labelcolor=INK,
    )


def _color_map(symbols: list[str], order: list[str] | None) -> dict[str, str]:
    order = order or symbols
    return {s: SERIES_COLORS[order.index(s) % len(SERIES_COLORS)] for s in symbols}


def _line_chart(
    frame: pd.DataFrame,
    title: str,
    subtitle: str,
    order: list[str] | None,
    formatter: FuncFormatter,
) -> Figure:
    fig, ax = _new_axes()
    colors = _color_map(list(frame.columns), order)
    ends: dict[str, tuple[float, str]] = {}
    for symbol in frame.columns:
        ax.plot(frame.index, frame[symbol], color=colors[symbol], linewidth=1.8, label=symbol)
        ends[symbol] = (float(frame[symbol].iloc[-1]), colors[symbol])
    ax.yaxis.set_major_formatter(formatter)
    ax.margins(x=0)
    _title(ax, title, subtitle)
    _label_line_ends(ax, ends, frame.index[-1])
    _legend(ax, len(frame.columns))
    fig.subplots_adjust(left=0.07, right=0.91, top=0.86, bottom=0.09)
    return fig


def growth_chart(
    prices: Mapping[str, pd.Series], title: str, order: list[str] | None = None
) -> Figure:
    """Growth of 100 from the first date all series share."""
    aligned = growth_of(align_prices(dict(prices)))
    subtitle = (
        f"Adjusted close rebased to 100 on {aligned.index[0]:%Y-%m-%d}, "
        f"through {aligned.index[-1]:%Y-%m-%d}"
    )
    return _line_chart(aligned, title, subtitle, order, FuncFormatter(lambda v, _: f"{v:.0f}"))


def drawdown_chart(
    prices: Mapping[str, pd.Series], title: str, order: list[str] | None = None
) -> Figure:
    """Decline from the running peak for each series."""
    aligned = align_prices(dict(prices))
    drawdowns = aligned.apply(drawdown_series)
    subtitle = "Percent below the highest prior adjusted close within the window"
    return _line_chart(
        drawdowns, title, subtitle, order, FuncFormatter(lambda v, _: f"{v * 100:.0f}%")
    )


def premium_chart(history: pd.DataFrame, title: str) -> Figure:
    """Premium/discount to NAV over time with the zero line and the period mean."""
    fig, ax = _new_axes()
    premium = history["premium"]
    color = SERIES_COLORS[0]
    ax.plot(premium.index, premium, color=color, linewidth=1.6)
    ax.fill_between(premium.index, premium, 0, color=color, alpha=0.12, linewidth=0)
    ax.axhline(0, color=INK, linewidth=0.8)
    mean = float(premium.mean())
    ax.axhline(mean, color=MUTED, linewidth=0.9, linestyle=(0, (4, 3)))
    ax.annotate(
        f"mean {mean * 100:+.1f}%", xy=(premium.index[-1], mean), xytext=(6, 0),
        textcoords="offset points", fontsize=8.5, color=MUTED, va="center", annotation_clip=False,
    )  # fmt: skip
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda v, _: "0%" if abs(v) < 1e-9 else f"{v * 100:+.0f}%")
    )
    ax.margins(x=0)
    _title(ax, title, "Market close divided by NAV per unit, minus 1. Above zero is a premium.")
    fig.subplots_adjust(left=0.07, right=0.89, top=0.86, bottom=0.09)
    return fig


def price_nav_chart(history: pd.DataFrame, title: str, currency: str) -> Figure:
    """Market price and NAV per unit on one axis, in the same currency."""
    fig, ax = _new_axes()
    ax.plot(history.index, history["nav"], color=NAV_COLOR, linewidth=1.6, label="NAV per unit")
    ax.plot(history.index, history["price"], color=SERIES_COLORS[0], linewidth=1.8, label="Price")
    ax.margins(x=0)
    _title(ax, title, f"Unadjusted close and reported NAV per unit, {currency}")
    _label_line_ends(
        ax,
        {
            "Price": (float(history["price"].iloc[-1]), SERIES_COLORS[0]),
            "NAV": (float(history["nav"].iloc[-1]), NAV_COLOR),
        },
        history.index[-1],
    )
    _legend(ax, 2)
    fig.subplots_adjust(left=0.07, right=0.91, top=0.86, bottom=0.09)
    return fig


def figure_to_png(fig: Figure) -> bytes:
    """Render a figure to PNG bytes and close it."""
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=_DPI, facecolor="white")
    plt.close(fig)
    return buffer.getvalue()
