"""Plain-text formatting for terminal output."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import pandas as pd

MISSING = "n/a"


def fmt_pct(value: float, digits: int = 2, signed: bool = True) -> str:
    """Format a fraction as a percentage: 0.1234 -> '+12.34%'."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return MISSING
    sign = "+" if signed else ""
    return f"{value * 100:{sign}.{digits}f}%"


def fmt_weight(value: float, digits: int = 2) -> str:
    """Format a number already in percent units: 12.5 -> '12.50%'."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return MISSING
    return f"{value:.{digits}f}%"


def fmt_num(value: float, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return MISSING
    return f"{value:.{digits}f}"


def fmt_date(value: object) -> str:
    if value is None or pd.isna(value):
        return MISSING
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def render_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Fixed-width table. First column is left-aligned, the rest right-aligned."""
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: Sequence[str]) -> str:
        parts = [cells[0].ljust(widths[0])]
        parts += [cell.rjust(widths[i]) for i, cell in enumerate(cells) if i > 0]
        return "  ".join(parts).rstrip()

    rule = "  ".join("-" * w for w in widths)
    return "\n".join([line(headers), rule, *(line(row) for row in rows)])


def frame_to_rows(
    frame: pd.DataFrame, formatter: Callable[[float], str], index_label: str = ""
) -> tuple[list[str], list[list[str]]]:
    """Convert a numeric frame into headers and string rows for :func:`render_table`."""
    headers = [index_label, *[str(c) for c in frame.columns]]
    rows = [[str(idx), *[formatter(v) for v in row]] for idx, row in frame.iterrows()]
    return headers, rows
