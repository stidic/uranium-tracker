"""Build the single-file HTML report.

The page has no external requests: styles are inline and charts are PNG images
embedded as base64 data URIs.
"""

from __future__ import annotations

import base64
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from html import escape

import pandas as pd

from uranium_tracker import __version__, summary
from uranium_tracker.data.store import DataNotFoundError, LocalStore
from uranium_tracker.formatting import fmt_date, fmt_num, fmt_pct, fmt_weight
from uranium_tracker.instruments import get_instrument
from uranium_tracker.report import charts

_CSS = """
:root { --ink: #111111; --muted: #6b6b6b; --rule: #111111; --soft: #e4e4e4; }
* { box-sizing: border-box; }
body { margin: 0; background: #ffffff; color: var(--ink);
  font-family: "Inter Tight", Inter, "Helvetica Neue", Helvetica, Arial, sans-serif;
  font-size: 15px; line-height: 1.5; }
main { max-width: 1040px; margin: 0 auto; padding: 48px 24px 64px; }
h1 { font-size: 44px; line-height: 1.05; font-weight: 800; letter-spacing: -0.02em;
  margin: 0 0 12px; }
h2 { font-size: 24px; font-weight: 800; letter-spacing: -0.01em; margin: 0 0 16px; }
h3 { font-size: 15px; font-weight: 800; margin: 28px 0 8px; }
p { margin: 0 0 12px; max-width: 76ch; }
section { border-top: 1px solid var(--rule); padding: 28px 0 12px; margin-top: 28px; }
.mono, th, .meta, figcaption, code { font-family: "JetBrains Mono", ui-monospace, SFMono-Regular,
  Menlo, Consolas, monospace; }
.meta { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
.notice { border: 1px solid var(--rule); padding: 12px 16px; margin: 20px 0 0; font-size: 14px; }
.notice strong { text-transform: uppercase; letter-spacing: 0.04em; font-size: 12px;
  font-family: "JetBrains Mono", ui-monospace, Menlo, Consolas, monospace; }
table { border-collapse: collapse; width: 100%; margin: 4px 0 16px; font-size: 14px; }
th { font-size: 11.5px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.04em;
  color: var(--muted); text-align: right; padding: 6px 10px; border-bottom: 1px solid var(--rule); }
td { text-align: right; padding: 6px 10px; border-bottom: 1px solid var(--soft);
  font-variant-numeric: tabular-nums; }
th:first-child, td:first-child { text-align: left; padding-left: 0; }
td:first-child { font-weight: 600; }
.wrap { overflow-x: auto; }
figure { margin: 8px 0 20px; border: 1px solid var(--rule); }
figure img { display: block; width: 100%; height: auto; }
figcaption { font-size: 11.5px; color: var(--muted); padding: 8px 12px;
  border-top: 1px solid var(--rule); text-transform: uppercase; letter-spacing: 0.04em; }
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1px; background: var(--rule);
  border: 1px solid var(--rule); margin: 4px 0 20px; }
.stats div.cell { background: #ffffff; padding: 12px 14px; }
.stats .value { font-size: 24px; font-weight: 800; letter-spacing: -0.01em; }
dl.method { display: grid; grid-template-columns: 200px 1fr; gap: 8px 20px; margin: 0;
  font-size: 14px; }
dl.method dt { font-weight: 600; }
dl.method dd { margin: 0; }
code { font-size: 13px; }
footer { border-top: 1px solid var(--rule); margin-top: 40px; padding-top: 16px; font-size: 13px;
  color: var(--muted); }
footer p { max-width: none; }
@media (max-width: 640px) { h1 { font-size: 32px; } dl.method { grid-template-columns: 1fr; }
  .stats { grid-template-columns: repeat(2, 1fr); } }
"""

_SEQ_RGB = (42, 120, 214)  # shading for magnitudes (overlap, positive correlation)
_NEG_RGB = (235, 104, 52)  # shading for negative correlation


@dataclass
class Report:
    """Rendered report plus the chart images, keyed by a short name."""

    html: str
    charts: dict[str, bytes] = field(default_factory=dict)
    used_synthetic_data: bool = False


def _shade(value: float, scale: float, rgb: tuple[int, int, int] = _SEQ_RGB) -> str:
    """Inline background style whose strength follows ``|value| / scale``."""
    if not math.isfinite(value) or scale <= 0:
        return ""
    alpha = min(abs(value) / scale, 1.0) * 0.5
    return f' style="background: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {alpha:.3f})"'


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Rows are pre-rendered ``<td>`` strings or plain text cells."""
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = []
    for row in rows:
        cells = "".join(c if c.startswith("<td") else f"<td>{escape(c)}</td>" for c in row)
        body.append(f"<tr>{cells}</tr>")
    return (
        f'<div class="wrap"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _matrix_table(
    matrix: pd.DataFrame,
    formatter: Callable[[float], str],
    scale: float,
    *,
    signed_colors: bool = False,
) -> str:
    rows = []
    for label, row in matrix.iterrows():
        cells = [str(label)]
        for value in row:
            rgb = _NEG_RGB if signed_colors and value < 0 else _SEQ_RGB
            cells.append(f"<td{_shade(float(value), scale, rgb)}>{escape(formatter(value))}</td>")
        rows.append(cells)
    return _table(["", *[str(c) for c in matrix.columns]], rows)


def _figure(png: bytes, alt: str, caption: str) -> str:
    encoded = base64.b64encode(png).decode("ascii")
    return (
        f'<figure><img alt="{escape(alt)}" src="data:image/png;base64,{encoded}">'
        f"<figcaption>{escape(caption)}</figcaption></figure>"
    )


def _stat(label: str, value: str) -> str:
    return (
        f'<div class="cell"><div class="meta">{escape(label)}</div>'
        f'<div class="value">{escape(value)}</div></div>'
    )


def _missing(section_title: str, error: Exception) -> str:
    return (
        f"<section><h2>{escape(section_title)}</h2>"
        f'<p class="mono">Section skipped: {escape(str(error))}</p></section>'
    )


def _tag(store: LocalStore) -> str:
    """Suffix for chart titles and captions. Call after the section's data is loaded."""
    return " (synthetic sample data)" if store.used_synthetic_data else ""


# --- sections ---------------------------------------------------------------------


def _performance_section(
    store: LocalStore,
    symbols: Sequence[str],
    windows: Sequence[str],
    risk_window: str,
    images: dict[str, bytes],
) -> str:
    prices = summary.load_adjusted_prices(store, symbols)
    tag = _tag(store)
    as_of = summary.common_as_of(prices)
    order = list(prices)

    returns = summary.returns_table(prices, windows, as_of)
    returns_rows = [[sym, *[fmt_pct(v) for v in row]] for sym, row in returns.iterrows()]

    risk = summary.risk_table(prices, risk_window, as_of)
    risk_rows = [
        [
            sym,
            fmt_date(r["start"]),
            fmt_pct(r["total_return"]),
            fmt_pct(r["annualized_return"]),
            fmt_pct(r["volatility"], signed=False),
            fmt_pct(r["max_drawdown"]),
            fmt_date(r["peak"]),
            fmt_date(r["trough"]),
        ]
        for sym, r in risk.iterrows()
    ]

    in_window = summary.windowed_prices(prices, risk_window, as_of)
    parts = [
        "<section><h2>Returns and risk</h2>",
        f'<p class="meta">As of {fmt_date(as_of)}, the latest date all symbols share</p>',
        "<h3>Total return by window</h3>",
        _table(["Symbol", *windows], returns_rows),
        f"<h3>Risk over {escape(risk_window)}</h3>",
        _table(
            [
                "Symbol",
                "Start",
                "Return",
                "Annualized",
                "Volatility",
                "Max drawdown",
                "Peak",
                "Trough",
            ],
            risk_rows,
        ),
    ]
    if len(in_window) >= 1:
        names = ", ".join(in_window)
        images["growth"] = charts.figure_to_png(
            charts.growth_chart(in_window, f"Growth of 100, {risk_window}{tag}", order)
        )
        parts.append(_figure(images["growth"], f"Growth of 100 for {names}", f"Growth of 100{tag}"))
        images["drawdown"] = charts.figure_to_png(
            charts.drawdown_chart(in_window, f"Drawdown, {risk_window}{tag}", order)
        )
        parts.append(_figure(images["drawdown"], f"Drawdown for {names}", f"Drawdown{tag}"))
    if len(in_window) >= 2:
        correlation = summary.window_correlation(prices, risk_window, as_of)
        parts += [
            f"<h3>Correlation of daily returns, {escape(risk_window)}</h3>",
            _matrix_table(correlation, lambda v: fmt_num(v, 2), 1.0, signed_colors=True),
        ]
    parts.append("</section>")
    return "".join(parts)


def _overlap_section(store: LocalStore, funds: Sequence[str], top: int) -> str:
    result = summary.build_overlap(store, funds, top=top)
    dates = ", ".join(f"{fund} {day.isoformat()}" for fund, day in result.as_of.items())
    parts = [
        "<section><h2>Holdings overlap</h2>",
        f'<p class="meta">Holdings as of: {escape(dates)}</p>',
        "<h3>Weight overlap, percent</h3>",
        "<p>Each cell is the sum, over names both funds hold, of the smaller of the two weights. "
        "The diagonal is the fund's total non-cash weight.</p>",
        _matrix_table(result.matrix, lambda v: fmt_weight(v, 1), 100.0),
    ]
    pair_rows = [
        [
            f"{p.fund_a} / {p.fund_b}",
            fmt_weight(p.weight_overlap, 1),
            str(p.shared_count),
            f"{p.count_a} / {p.count_b}",
        ]
        for p in result.pairs
    ]
    parts += [
        "<h3>Pairs</h3>",
        _table(["Pair", "Weight overlap", "Shared names", "Names in each"], pair_rows),
    ]

    labels = list(result.funds)
    if len(labels) > 2:
        common_rows = [
            [str(r["name"]), *[fmt_weight(r[label]) for label in labels]]
            for _, r in result.common.iterrows()
        ]
        parts.append(f"<h3>Held by all {len(labels)} funds ({len(common_rows)})</h3>")
        parts.append(
            _table(["Name", *labels], common_rows) if common_rows else "<p>No names in common.</p>"
        )
    for pair in result.pairs:
        shared_rows = [
            [str(r["name"]), fmt_weight(r["weight_a"]), fmt_weight(r["weight_b"])]
            for _, r in pair.shared.head(top).iterrows()
        ]
        parts.append(
            f"<h3>Largest shared names, {escape(pair.fund_a)} and {escape(pair.fund_b)}</h3>"
        )
        parts.append(
            _table(["Name", pair.fund_a, pair.fund_b], shared_rows)
            if shared_rows
            else "<p>No shared names.</p>"
        )
    for fund, table in result.unique.items():
        unique_rows = [[str(r["name"]), fmt_weight(r["weight"])] for _, r in table.iterrows()]
        parts.append(f"<h3>Largest names only in {escape(fund)}</h3>")
        parts.append(
            _table(["Name", "Weight"], unique_rows) if unique_rows else "<p>No unique names.</p>"
        )
    parts.append("</section>")
    return "".join(parts)


def _premium_section(store: LocalStore, symbol: str, images: dict[str, bytes]) -> str:
    result = summary.build_premium(store, symbol)
    tag = _tag(store)
    s = result.summary
    images["premium"] = charts.figure_to_png(
        charts.premium_chart(result.history, f"{result.symbol} premium/discount to NAV{tag}")
    )
    images["price_nav"] = charts.figure_to_png(
        charts.price_nav_chart(
            result.history, f"{result.symbol} price and NAV per unit{tag}", result.currency
        )
    )
    stats = "".join(
        [
            _stat(f"Latest, {fmt_date(s.end)}", fmt_pct(s.latest)),
            _stat("Mean", fmt_pct(s.mean)),
            _stat("Median", fmt_pct(s.median)),
            _stat(f"Low, {fmt_date(s.minimum_date)}", fmt_pct(s.minimum)),
            _stat(f"High, {fmt_date(s.maximum_date)}", fmt_pct(s.maximum)),
            _stat("Days at a discount", fmt_pct(s.share_of_days_at_discount, 1, signed=False)),
            _stat("Latest z-score", fmt_num(s.latest_z_score)),
            _stat("Latest percentile", fmt_num(s.latest_percentile, 1)),
        ]
    )
    return "".join(
        [
            "<section><h2>Premium/discount to NAV</h2>",
            f'<p class="meta">{escape(get_instrument(symbol).name)}. {s.observations} days with '
            f"both a close and a NAV, {fmt_date(s.start)} to {fmt_date(s.end)}</p>",
            f'<div class="stats">{stats}</div>',
            _figure(
                images["premium"],
                f"{result.symbol} premium or discount to NAV over time",
                f"Premium/discount to NAV{tag}",
            ),
            _figure(
                images["price_nav"],
                f"{result.symbol} price and NAV per unit over time",
                f"Price and NAV per unit, {result.currency}{tag}",
            ),
            "</section>",
        ]
    )


_METHOD = """
<section><h2>How the numbers are computed</h2>
<dl class="method">
<dt>Total return</dt><dd><code>P_end / P_start - 1</code> on adjusted closes. <code>P_start</code>
is the last close on or before the window's start date. Shown as n/a when the history does not reach
back that far.</dd>
<dt>Annualized return</dt><dd><code>(P_end / P_start) ^ (365.25 / calendar days) - 1</code>.</dd>
<dt>Volatility</dt><dd>Sample standard deviation of simple daily returns times
<code>sqrt(252)</code>.</dd>
<dt>Max drawdown</dt><dd>Minimum over the window of <code>P_t / max(P_0..P_t) - 1</code>.</dd>
<dt>Correlation</dt><dd>Pearson correlation of simple daily returns, using only dates every symbol
traded.</dd>
<dt>Weight overlap</dt><dd><code>sum of min(w_a, w_b)</code> over names both funds hold. Cash rows
are excluded. Weights are percent of net assets as reported.</dd>
<dt>Premium/discount</dt><dd><code>close / NAV per unit - 1</code> on dates that have both,
in one currency. The close is unadjusted.</dd>
</dl></section>
"""


def build_report(
    store: LocalStore,
    *,
    symbols: Sequence[str],
    funds: Sequence[str],
    trust_symbol: str,
    windows: Sequence[str] = summary.DEFAULT_WINDOWS,
    risk_window: str = "1Y",
    top: int = 5,
    generated_at: datetime | None = None,
) -> Report:
    """Run every analysis against the store and render one HTML document.

    A section whose input files are missing is replaced by a short note, so a
    partial data directory still yields a report.
    """
    images: dict[str, bytes] = {}

    sections: list[str] = []
    builders: list[tuple[str, Callable[[], str]]] = [
        (
            "Returns and risk",
            lambda: _performance_section(store, symbols, windows, risk_window, images),
        ),
        ("Holdings overlap", lambda: _overlap_section(store, funds, top)),
        (
            "Premium/discount to NAV",
            lambda: _premium_section(store, trust_symbol, images),
        ),
    ]
    for title, builder in builders:
        try:
            sections.append(builder())
        except (DataNotFoundError, ValueError) as exc:
            sections.append(_missing(title, exc))

    synthetic = store.used_synthetic_data
    files = ", ".join(str(path) for path in store.synthetic_files)
    synthetic_text = (
        "This report was built from synthetic sample data. Every price, NAV, weight and "
        "company name in it is generated for demonstration and is not market data."
    )
    notice = (
        f'<div class="notice"><strong>Synthetic sample data</strong><br>{synthetic_text}</div>'
        if synthetic
        else ""
    )
    footer_synthetic = (
        f"<p><strong>{synthetic_text}</strong> "
        f'Files read: <span class="mono">{escape(files)}</span></p>'
        if synthetic
        else ""
    )
    stamp = (generated_at or datetime.now().astimezone()).strftime("%Y-%m-%d %H:%M %Z").strip()
    title = "Uranium vehicles report" + (" (synthetic sample data)" if synthetic else "")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<header>
<p class="meta">uranium-tracker {__version__} / generated {escape(stamp)}</p>
<h1>Uranium vehicles report</h1>
<p>{escape(", ".join(s.upper() for s in symbols))}. Returns and risk, ETF holdings overlap, and the
Sprott Physical Uranium Trust premium/discount to NAV.</p>
{notice}
</header>
{"".join(sections)}
{_METHOD}
<footer>
{footer_synthetic}
<p>Data directory: <span class="mono">{escape(str(store.root))}</span>. Figures are only as accurate
as the files in it. Not investment advice.</p>
</footer>
</main>
</body>
</html>
"""
    return Report(html=html, charts=images, used_synthetic_data=synthetic)
