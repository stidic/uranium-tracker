"""Command line interface."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from uranium_tracker import __version__, summary
from uranium_tracker.data.holdings import HoldingsFormatError, read_issuer_holdings
from uranium_tracker.data.http import FetchError
from uranium_tracker.data.prices import FETCHERS, get_fetcher
from uranium_tracker.data.store import DataNotFoundError, LocalStore
from uranium_tracker.formatting import (
    fmt_date,
    fmt_num,
    fmt_pct,
    fmt_weight,
    frame_to_rows,
    render_table,
)
from uranium_tracker.instruments import (
    DEFAULT_SYMBOLS,
    ETF_SYMBOLS,
    TRUST_SYMBOLS,
    get_instrument,
)

SYNTHETIC_NOTE = (
    "NOTE: synthetic sample data. These numbers are generated for demonstration "
    "and are not market data."
)


def _parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Expected a date as YYYY-MM-DD, got {text!r}") from None


def _symbols(values: Sequence[str], default: Sequence[str]) -> list[str]:
    chosen = [v.upper() for v in values] or list(default)
    for symbol in chosen:
        get_instrument(symbol)  # raises KeyError with the list of known symbols
    return chosen


def _emit(store: LocalStore, blocks: Sequence[str]) -> None:
    """Print output blocks, led by the synthetic-data note when it applies."""
    if store.used_synthetic_data:
        print(SYNTHETIC_NOTE)
        print()
    print("\n\n".join(blocks))


# --- commands ---------------------------------------------------------------------


def cmd_compare(args: argparse.Namespace, store: LocalStore) -> int:
    symbols = _symbols(args.symbols, DEFAULT_SYMBOLS)
    windows = [w.strip().upper() for w in args.windows.split(",") if w.strip()]
    prices = summary.load_adjusted_prices(store, symbols)
    as_of = pd.Timestamp(args.as_of) if args.as_of else summary.common_as_of(prices)

    returns = summary.returns_table(prices, windows, as_of)
    blocks = [
        f"Total return by window, as of {fmt_date(as_of)}\n"
        + render_table(*frame_to_rows(returns, fmt_pct, "Symbol"))
    ]

    risk = summary.risk_table(prices, args.window, as_of)
    risk_rows = [
        [
            symbol,
            fmt_date(row["start"]),
            fmt_pct(row["total_return"]),
            fmt_pct(row["annualized_return"]),
            fmt_pct(row["volatility"], signed=False),
            fmt_pct(row["max_drawdown"]),
            fmt_date(row["peak"]),
            fmt_date(row["trough"]),
        ]
        for symbol, row in risk.iterrows()
    ]
    blocks.append(
        f"Risk over {args.window.upper()}\n"
        + render_table(
            ["Symbol", "Start", "Return", "Annualized", "Vol", "Max DD", "Peak", "Trough"],
            risk_rows,
        )
    )

    if len(summary.windowed_prices(prices, args.window, as_of)) >= 2:
        correlation = summary.window_correlation(prices, args.window, as_of)
        blocks.append(
            f"Correlation of daily returns over {args.window.upper()}\n"
            + render_table(*frame_to_rows(correlation, lambda v: fmt_num(v, 2)))
        )
    _emit(store, blocks)
    return 0


def cmd_overlap(args: argparse.Namespace, store: LocalStore) -> int:
    funds = _symbols(args.funds, ETF_SYMBOLS)
    result = summary.build_overlap(store, funds, top=args.top, normalize=args.normalize)
    labels = list(result.funds)

    dates = ", ".join(f"{fund} {day.isoformat()}" for fund, day in result.as_of.items())
    basis = "non-cash weights rescaled to 100" if result.normalized else "weights as reported"
    blocks = [
        f"Holdings as of: {dates}\n"
        f"Weight overlap in percent ({basis})\n"
        + render_table(*frame_to_rows(result.matrix, lambda v: fmt_weight(v, 1)))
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
    blocks.append(render_table(["Pair", "Overlap", "Shared", "Names in each"], pair_rows))

    if len(labels) > 2:
        rows = [
            [str(r["name"]), *[fmt_weight(r[label]) for label in labels]]
            for _, r in result.common.iterrows()
        ]
        body = render_table(["Name", *labels], rows) if rows else "(none)"
        blocks.append(f"Held by all {len(labels)} funds ({len(rows)})\n{body}")
    for pair in result.pairs:
        rows = [
            [str(r["name"]), fmt_weight(r["weight_a"]), fmt_weight(r["weight_b"])]
            for _, r in pair.shared.head(args.top).iterrows()
        ]
        body = render_table(["Name", pair.fund_a, pair.fund_b], rows) if rows else "(none)"
        blocks.append(f"Largest shared names, {pair.fund_a} and {pair.fund_b}\n{body}")
    for fund, table in result.unique.items():
        rows = [[str(r["name"]), fmt_weight(r["weight"])] for _, r in table.iterrows()]
        body = render_table(["Name", "Weight"], rows) if rows else "(none)"
        blocks.append(f"Largest names only in {fund}\n{body}")
    _emit(store, blocks)
    return 0


def cmd_premium(args: argparse.Namespace, store: LocalStore) -> int:
    result = summary.build_premium(store, args.symbol)
    s = result.summary
    stats = [
        ["Observations", str(s.observations)],
        ["Period", f"{fmt_date(s.start)} to {fmt_date(s.end)}"],
        ["Latest", fmt_pct(s.latest)],
        ["Mean", fmt_pct(s.mean)],
        ["Median", fmt_pct(s.median)],
        ["Low", f"{fmt_pct(s.minimum)} on {fmt_date(s.minimum_date)}"],
        ["High", f"{fmt_pct(s.maximum)} on {fmt_date(s.maximum_date)}"],
        ["Days at a discount", fmt_pct(s.share_of_days_at_discount, 1, signed=False)],
        ["Latest z-score", fmt_num(s.latest_z_score)],
        ["Latest percentile", fmt_num(s.latest_percentile, 1)],
    ]
    blocks = [
        f"{result.symbol} premium/discount to NAV per unit ({result.currency})\n"
        + render_table(["Statistic", "Value"], stats)
    ]
    if args.tail > 0:
        tail_rows = [
            [fmt_date(day), fmt_num(r["price"], 4), fmt_num(r["nav"], 4), fmt_pct(r["premium"])]
            for day, r in result.history.tail(args.tail).iterrows()
        ]
        blocks.append(
            f"Last {len(tail_rows)} observations\n"
            + render_table(["Date", "Close", "NAV", "Premium"], tail_rows)
        )
    _emit(store, blocks)
    if args.csv:
        result.history.to_csv(args.csv, date_format="%Y-%m-%d", index_label="date")
        print(f"\nWrote {args.csv}")
    return 0


def cmd_report(args: argparse.Namespace, store: LocalStore) -> int:
    from uranium_tracker.report.html import build_report  # imports matplotlib

    report = build_report(
        store,
        symbols=_symbols(args.symbols, DEFAULT_SYMBOLS),
        funds=list(ETF_SYMBOLS),
        trust_symbol=args.trust_symbol,
        risk_window=args.window.upper(),
        top=args.top,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.html, encoding="utf-8")
    if report.used_synthetic_data:
        print(SYNTHETIC_NOTE)
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
    if args.save_charts:
        folder = Path(args.save_charts)
        folder.mkdir(parents=True, exist_ok=True)
        prefix = "synthetic_" if report.used_synthetic_data else ""
        for name, png in report.charts.items():
            path = folder / f"{prefix}{name}.png"
            path.write_bytes(png)
            print(f"Wrote {path}")
    return 0


def cmd_fetch(args: argparse.Namespace, store: LocalStore) -> int:
    symbols = _symbols(args.symbols, DEFAULT_SYMBOLS)
    fetcher = get_fetcher(args.source)
    end = args.end or date.today()
    start = args.start or end - timedelta(days=365 * 5)
    failures = 0
    for symbol in symbols:
        try:
            frame = fetcher.fetch(get_instrument(symbol), start, end)
        except FetchError as exc:
            failures += 1
            print(f"{symbol}: failed ({exc})", file=sys.stderr)
            continue
        if frame.empty:
            failures += 1
            print(f"{symbol}: no rows returned", file=sys.stderr)
            continue
        path = store.save_prices(symbol, frame)
        print(f"{symbol}: {len(frame)} rows, {fmt_date(frame.index[0])} to "
              f"{fmt_date(frame.index[-1])} -> {path}")  # fmt: skip
    return 1 if failures else 0


def cmd_import_holdings(args: argparse.Namespace, store: LocalStore) -> int:
    fund = get_instrument(args.fund).symbol
    frame, detected = read_issuer_holdings(args.file)
    as_of = args.as_of or detected
    if as_of is None:
        print("No as-of date found in the file. Pass --as-of YYYY-MM-DD.", file=sys.stderr)
        return 2
    path = store.save_holdings(fund, frame, as_of)
    securities = frame.loc[~frame["is_cash"]]
    print(
        f"{fund}: {len(securities)} securities, {len(frame) - len(securities)} cash rows, "
        f"weights sum to {frame['weight'].sum():.2f}%, as of {as_of.isoformat()} -> {path}"
    )
    return 0


def cmd_nav_add(args: argparse.Namespace, store: LocalStore) -> int:
    path = store.add_nav(args.date, args.nav, args.currency)
    print(f"Recorded NAV {args.nav} {args.currency.upper()} for {args.date.isoformat()} -> {path}")
    return 0


# --- parser -----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uranium-tracker",
        description="Compare uranium and nuclear investment vehicles from local data files.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("URANIUM_TRACKER_DATA", "data"),
        help="data directory (default: $URANIUM_TRACKER_DATA or ./data)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compare", help="returns, volatility, drawdown and correlation")
    p.add_argument("symbols", nargs="*", help=f"default: {' '.join(DEFAULT_SYMBOLS)}")
    p.add_argument("--window", default="1Y", help="window for risk and correlation (default: 1Y)")
    p.add_argument(
        "--windows",
        default=",".join(summary.DEFAULT_WINDOWS),
        help="comma-separated return windows, e.g. 1M,3M,YTD,1Y,MAX",
    )
    p.add_argument("--as-of", type=_parse_date, help="end date (default: latest shared date)")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("overlap", help="holdings overlap between ETFs")
    p.add_argument("funds", nargs="*", help=f"default: {' '.join(ETF_SYMBOLS)}")
    p.add_argument("--top", type=int, default=5, help="rows per list (default: 5)")
    p.add_argument(
        "--normalize", action="store_true", help="rescale non-cash weights to sum to 100 first"
    )
    p.set_defaults(func=cmd_overlap)

    p = sub.add_parser("premium", help="Sprott Physical Uranium Trust premium/discount to NAV")
    p.add_argument("--symbol", default="SRUUF", choices=TRUST_SYMBOLS, type=str.upper)
    p.add_argument("--tail", type=int, default=5, help="recent rows to print (default: 5)")
    p.add_argument("--csv", help="also write the full history to this CSV file")
    p.set_defaults(func=cmd_premium)

    p = sub.add_parser("report", help="write a self-contained HTML report")
    p.add_argument("symbols", nargs="*", help=f"default: {' '.join(DEFAULT_SYMBOLS)}")
    p.add_argument("--out", default="report.html", help="output file (default: report.html)")
    p.add_argument("--window", default="1Y", help="window for charts and risk (default: 1Y)")
    p.add_argument("--trust-symbol", default="SRUUF", choices=TRUST_SYMBOLS, type=str.upper)
    p.add_argument("--top", type=int, default=5, help="rows per holdings list (default: 5)")
    p.add_argument("--save-charts", metavar="DIR", help="also write the charts as PNG files")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("fetch", help="download price history into the data directory")
    p.add_argument("symbols", nargs="*", help=f"default: {' '.join(DEFAULT_SYMBOLS)}")
    p.add_argument("--source", default="yahoo", choices=sorted(FETCHERS))
    p.add_argument("--start", type=_parse_date, help="default: five years before --end")
    p.add_argument("--end", type=_parse_date, help="default: today")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("import-holdings", help="normalize an issuer holdings file")
    p.add_argument("fund", help=f"one of: {' '.join(ETF_SYMBOLS)}")
    p.add_argument("file", help="holdings file downloaded from the issuer (.csv or .xlsx)")
    p.add_argument("--as-of", type=_parse_date, help="holdings date if the file does not state it")
    p.set_defaults(func=cmd_import_holdings)

    p = sub.add_parser("nav-add", help="record one NAV per unit observation for the trust")
    p.add_argument("--date", type=_parse_date, required=True)
    p.add_argument("--nav", type=float, required=True, help="NAV per unit")
    p.add_argument("--currency", default="USD", choices=["USD", "CAD"], type=str.upper)
    p.set_defaults(func=cmd_nav_add)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = LocalStore(args.data_dir)
    try:
        return int(args.func(args, store))
    except (DataNotFoundError, HoldingsFormatError, KeyError, ValueError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print(f"error: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
