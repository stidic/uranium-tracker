"""Live price fetchers.

Every fetcher returns the same frame: a ``DatetimeIndex`` named ``date`` (the
exchange-local trading date, no time zone) and two float columns:

``close``
    Unadjusted closing price. Used for premium/discount to NAV.
``adj_close``
    Close adjusted for splits and distributions. Used for total return.

Parsing is split from transport so the parsers can be tested against payloads
shaped like the real responses without network access.
"""

from __future__ import annotations

import io
import json
import os
from datetime import UTC, date, datetime, time
from typing import Any, Protocol
from urllib.parse import quote, urlencode

import pandas as pd

from uranium_tracker.data.http import FetchError, HttpGet, urllib_get
from uranium_tracker.instruments import Instrument

PRICE_COLUMNS = ["close", "adj_close"]


class PriceFetcher(Protocol):
    """Anything that can download a daily price history for an instrument."""

    name: str

    def fetch(self, instrument: Instrument, start: date, end: date) -> pd.DataFrame: ...


def _finalize(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.dropna(subset=["close"])
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    frame.index.name = "date"
    return frame[PRICE_COLUMNS].astype(float)


# --- Yahoo Finance chart endpoint -------------------------------------------------


def parse_yahoo_chart(payload: bytes | str | dict[str, Any]) -> pd.DataFrame:
    """Parse a response from Yahoo's ``/v8/finance/chart/{symbol}`` endpoint.

    The endpoint returns JSON shaped like::

        {"chart": {"result": [{
            "meta": {"gmtoffset": -18000, ...},
            "timestamp": [1704205800, ...],
            "indicators": {
                "quote": [{"close": [...], "open": [...], ...}],
                "adjclose": [{"adjclose": [...]}]
            }}],
          "error": null}}

    Timestamps are epoch seconds at the session open. ``meta.gmtoffset`` shifts
    them to exchange-local time before the date is taken. Individual closes can
    be ``null`` (for example on a halted day) and are dropped.
    """
    data = json.loads(payload) if isinstance(payload, bytes | str) else payload
    chart = data.get("chart") or {}
    if chart.get("error"):
        err = chart["error"]
        raise FetchError(f"Yahoo error {err.get('code')}: {err.get('description')}")
    results = chart.get("result") or []
    if not results:
        raise FetchError("Yahoo response has no chart result.")
    result = results[0]

    timestamps = result.get("timestamp") or []
    if not timestamps:
        raise FetchError("Yahoo response has no price rows for the requested range.")
    indicators = result.get("indicators") or {}
    closes = (indicators.get("quote") or [{}])[0].get("close")
    if closes is None or len(closes) != len(timestamps):
        raise FetchError("Yahoo response is missing the close series.")
    adjclose_blocks = indicators.get("adjclose") or []
    adj_closes = adjclose_blocks[0].get("adjclose") if adjclose_blocks else None
    if adj_closes is None or len(adj_closes) != len(timestamps):
        # The block is absent when Yahoo has no adjustment data for the symbol.
        adj_closes = closes

    offset = int((result.get("meta") or {}).get("gmtoffset") or 0)
    local_dates = pd.to_datetime([ts + offset for ts in timestamps], unit="s").normalize()
    frame = pd.DataFrame({"close": closes, "adj_close": adj_closes}, index=local_dates)
    frame = frame.astype(float)
    frame["adj_close"] = frame["adj_close"].fillna(frame["close"])
    return _finalize(frame)


class YahooChartFetcher:
    """Daily history from Yahoo Finance's chart endpoint.

    The endpoint is public but unofficial and undocumented by Yahoo. It can
    change, rate limit, or reject requests without notice.
    """

    name = "yahoo"
    base_url = "https://query1.finance.yahoo.com/v8/finance/chart"

    def __init__(self, http_get: HttpGet = urllib_get) -> None:
        self._http_get = http_get

    def build_url(self, instrument: Instrument, start: date, end: date) -> str:
        period1 = int(datetime.combine(start, time.min, tzinfo=UTC).timestamp())
        # period2 is exclusive, so move one day past the requested end date.
        period2 = int(datetime.combine(end, time.max, tzinfo=UTC).timestamp()) + 1
        query = urlencode(
            {
                "period1": period1,
                "period2": period2,
                "interval": "1d",
                "events": "div,splits",
                "includeAdjustedClose": "true",
            }
        )
        return f"{self.base_url}/{quote(instrument.yahoo_symbol)}?{query}"

    def fetch(self, instrument: Instrument, start: date, end: date) -> pd.DataFrame:
        frame = parse_yahoo_chart(self._http_get(self.build_url(instrument, start, end)))
        return frame.loc[pd.Timestamp(start) : pd.Timestamp(end)]


# --- Stooq CSV download -----------------------------------------------------------


def parse_stooq_csv(text: str | bytes) -> pd.DataFrame:
    """Parse Stooq's daily CSV: ``Date,Open,High,Low,Close,Volume``.

    Stooq answers HTTP 200 with a short plain-text message instead of CSV when a
    symbol is unknown or the daily request quota is used up, so the header is
    checked before parsing. Stooq serves one close series; it is stored as both
    ``close`` and ``adj_close``.
    """
    body = text.decode("utf-8", errors="replace") if isinstance(text, bytes) else text
    first_line = body.strip().splitlines()[0] if body.strip() else ""
    header = [column.strip().lower() for column in first_line.split(",")]
    if "date" not in header or "close" not in header:
        raise FetchError(f"Stooq did not return price data: {first_line[:120]!r}")
    raw = pd.read_csv(io.StringIO(body))
    raw.columns = [str(column).strip().lower() for column in raw.columns]
    frame = pd.DataFrame(
        {"close": pd.to_numeric(raw["close"], errors="coerce").to_numpy()},
        index=pd.to_datetime(raw["date"], format="%Y-%m-%d"),
    )
    frame["adj_close"] = frame["close"]
    return _finalize(frame)


class StooqFetcher:
    """Daily history from Stooq's CSV download.

    Stooq requires an API key for this endpoint. Pass it in or set the
    ``STOOQ_API_KEY`` environment variable. Stooq covers the US-listed ETFs
    here; the trust listings have no Stooq symbol configured.
    """

    name = "stooq"
    base_url = "https://stooq.com/q/d/l/"

    def __init__(self, api_key: str | None = None, http_get: HttpGet = urllib_get) -> None:
        self._api_key = api_key or os.environ.get("STOOQ_API_KEY")
        self._http_get = http_get

    def build_url(self, instrument: Instrument, start: date, end: date) -> str:
        if instrument.stooq_symbol is None:
            raise FetchError(f"No Stooq symbol is configured for {instrument.symbol}.")
        if not self._api_key:
            raise FetchError("Stooq needs an API key. Set STOOQ_API_KEY or use --source yahoo.")
        query = urlencode(
            {
                "s": instrument.stooq_symbol,
                "d1": start.strftime("%Y%m%d"),
                "d2": end.strftime("%Y%m%d"),
                "i": "d",
                "apikey": self._api_key,
            }
        )
        return f"{self.base_url}?{query}"

    def fetch(self, instrument: Instrument, start: date, end: date) -> pd.DataFrame:
        frame = parse_stooq_csv(self._http_get(self.build_url(instrument, start, end)))
        return frame.loc[pd.Timestamp(start) : pd.Timestamp(end)]


FETCHERS: dict[str, type[YahooChartFetcher] | type[StooqFetcher]] = {
    YahooChartFetcher.name: YahooChartFetcher,
    StooqFetcher.name: StooqFetcher,
}


def get_fetcher(name: str) -> PriceFetcher:
    """Build a fetcher by name (``yahoo`` or ``stooq``)."""
    try:
        return FETCHERS[name.lower()]()
    except KeyError:
        raise ValueError(
            f"Unknown price source {name!r}. Choose from: {', '.join(FETCHERS)}"
        ) from None
