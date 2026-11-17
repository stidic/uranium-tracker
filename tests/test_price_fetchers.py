"""Parser and URL tests for the live price fetchers.

No test here opens a network connection. Fetchers get a fake transport that
returns the synthetic payloads in tests/fixtures/.
"""

from __future__ import annotations

from datetime import date
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from uranium_tracker.data.http import FetchError
from uranium_tracker.data.prices import (
    StooqFetcher,
    YahooChartFetcher,
    get_fetcher,
    parse_stooq_csv,
    parse_yahoo_chart,
)
from uranium_tracker.instruments import get_instrument


def test_parse_yahoo_chart(fixtures_dir):
    payload = (fixtures_dir / "synthetic_yahoo_chart_response.json").read_bytes()
    frame = parse_yahoo_chart(payload)
    # The null close on the third bar is dropped. Dates are exchange-local.
    assert list(frame.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-05"]))
    assert list(frame["close"]) == [10.5, 10.25, 11.0]
    assert list(frame["adj_close"]) == [10.29, 10.045, 11.0]
    assert frame.index.name == "date"


def test_parse_yahoo_chart_uses_gmtoffset_for_the_local_date():
    # 2024-01-02 23:30 UTC is 2024-01-03 08:30 in a UTC+9 market.
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"gmtoffset": 32400},
                    "timestamp": [1704238200],
                    "indicators": {"quote": [{"close": [5.0]}]},
                }
            ],
            "error": None,
        }
    }
    frame = parse_yahoo_chart(payload)
    assert frame.index[0] == pd.Timestamp("2024-01-03")
    assert frame["adj_close"].iloc[0] == 5.0  # falls back to close when adjclose is absent


def test_parse_yahoo_chart_raises_on_error_payload():
    payload = {
        "chart": {"result": None, "error": {"code": "Not Found", "description": "No data found"}}
    }
    with pytest.raises(FetchError, match="Not Found"):
        parse_yahoo_chart(payload)


def test_parse_yahoo_chart_raises_on_empty_range():
    payload = {"chart": {"result": [{"meta": {}, "indicators": {"quote": [{}]}}], "error": None}}
    with pytest.raises(FetchError, match="no price rows"):
        parse_yahoo_chart(payload)


def test_yahoo_fetcher_builds_url_and_trims_to_range(fixtures_dir):
    payload = (fixtures_dir / "synthetic_yahoo_chart_response.json").read_bytes()
    seen: list[str] = []

    def fake_get(url: str) -> bytes:
        seen.append(url)
        return payload

    fetcher = YahooChartFetcher(http_get=fake_get)
    frame = fetcher.fetch(get_instrument("U.UN"), date(2024, 1, 3), date(2024, 1, 5))

    url = urlparse(seen[0])
    query = parse_qs(url.query)
    assert url.netloc == "query1.finance.yahoo.com"
    assert url.path == "/v8/finance/chart/U-UN.TO"
    assert query["interval"] == ["1d"]
    assert query["period1"] == ["1704240000"]  # 2024-01-03 00:00:00 UTC
    assert query["period2"] == ["1704499200"]  # 2024-01-06 00:00:00 UTC, exclusive
    assert list(frame.index) == list(pd.to_datetime(["2024-01-03", "2024-01-05"]))


def test_parse_stooq_csv(fixtures_dir):
    frame = parse_stooq_csv((fixtures_dir / "synthetic_stooq_daily.csv").read_bytes())
    assert list(frame.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-05"]))
    assert list(frame["close"]) == [10.5, 10.25, 11.0]
    assert frame["adj_close"].equals(frame["close"])


@pytest.mark.parametrize("body", ["No data", "Exceeded the daily hits limit", ""])
def test_parse_stooq_csv_rejects_non_csv_bodies(body):
    with pytest.raises(FetchError, match="did not return price data"):
        parse_stooq_csv(body)


def test_stooq_fetcher_builds_url(fixtures_dir):
    payload = (fixtures_dir / "synthetic_stooq_daily.csv").read_bytes()
    seen: list[str] = []

    def fake_get(url: str) -> bytes:
        seen.append(url)
        return payload

    fetcher = StooqFetcher(api_key="test-key", http_get=fake_get)
    frame = fetcher.fetch(get_instrument("URNM"), date(2024, 1, 1), date(2024, 1, 3))

    query = parse_qs(urlparse(seen[0]).query)
    assert query == {
        "s": ["urnm.us"],
        "d1": ["20240101"],
        "d2": ["20240103"],
        "i": ["d"],
        "apikey": ["test-key"],
    }
    assert len(frame) == 2


def test_stooq_fetcher_requires_key_and_symbol(monkeypatch):
    monkeypatch.delenv("STOOQ_API_KEY", raising=False)
    with pytest.raises(FetchError, match="API key"):
        StooqFetcher().build_url(get_instrument("URNM"), date(2024, 1, 1), date(2024, 1, 2))
    with pytest.raises(FetchError, match="No Stooq symbol"):
        StooqFetcher(api_key="k").build_url(
            get_instrument("SRUUF"), date(2024, 1, 1), date(2024, 1, 2)
        )


def test_get_fetcher():
    assert get_fetcher("yahoo").name == "yahoo"
    assert get_fetcher("STOOQ").name == "stooq"
    with pytest.raises(ValueError, match="Unknown price source"):
        get_fetcher("nope")
