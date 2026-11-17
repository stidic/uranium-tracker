from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from uranium_tracker.data.store import DataNotFoundError, LocalStore


@pytest.fixture
def store(fixtures_dir) -> LocalStore:
    return LocalStore(fixtures_dir / "data")


def test_load_prices_reads_synthetic_file_and_records_it(store):
    assert not store.used_synthetic_data
    frame = store.load_prices("aaa")
    assert list(frame["adj_close"]) == [100.0, 110.0, 99.0, 120.0]
    assert store.used_synthetic_data
    assert store.synthetic_files == [Path("prices/synthetic_AAA.csv")]


def test_missing_prices_raise_with_a_hint(store):
    with pytest.raises(DataNotFoundError, match="uranium-tracker fetch NOPE"):
        store.load_prices("NOPE")


def test_real_file_takes_precedence_over_synthetic(tmp_path):
    store = LocalStore(tmp_path)
    index = pd.to_datetime(["2024-01-02"])
    (tmp_path / "prices").mkdir()
    pd.DataFrame({"close": [1.0], "adj_close": [1.0]}, index=index).rename_axis("date").to_csv(
        tmp_path / "prices" / "synthetic_URNM.csv"
    )
    store.save_prices("URNM", pd.DataFrame({"close": [2.0], "adj_close": [2.0]}, index=index))
    assert store.load_prices("URNM")["close"].iloc[0] == 2.0
    assert not store.used_synthetic_data


def test_save_prices_merges_by_date(tmp_path):
    store = LocalStore(tmp_path)
    first = pd.DataFrame(
        {"close": [1.0, 2.0], "adj_close": [1.0, 2.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    second = pd.DataFrame(
        {"close": [2.5, 3.0], "adj_close": [2.4, 3.0]},
        index=pd.to_datetime(["2024-01-03", "2024-01-04"]),
    )
    store.save_prices("URNM", first)
    store.save_prices("URNM", second)
    merged = store.load_prices("URNM")
    assert list(merged["close"]) == [1.0, 2.5, 3.0]
    assert list(merged["adj_close"]) == [1.0, 2.4, 3.0]
    assert store.available_price_symbols() == ["URNM"]


def test_holdings_round_trip(tmp_path):
    store = LocalStore(tmp_path)
    frame = pd.DataFrame(
        {
            "name": ["Xenon Corp", "Cash"],
            "ticker": ["X", ""],
            "weight": [99.0, 1.0],
            "is_cash": [False, True],
        }
    )
    store.save_holdings("URNM", frame, date(2025, 6, 30))
    loaded, as_of = store.load_holdings("urnm")
    assert as_of == date(2025, 6, 30)
    pd.testing.assert_frame_equal(loaded, frame)


def test_load_nav_filters_by_currency(store):
    usd = store.load_nav("USD")
    assert list(usd.index) == list(
        pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-05"])
    )
    assert list(store.load_nav("cad")) == [13.0]
    with pytest.raises(DataNotFoundError, match="no NAV rows in EUR"):
        store.load_nav("EUR")


def test_add_nav_inserts_and_replaces(tmp_path):
    store = LocalStore(tmp_path)
    store.add_nav(date(2024, 1, 3), 10.5, "USD")
    store.add_nav(date(2024, 1, 2), 10.0, "usd")
    store.add_nav(date(2024, 1, 3), 14.0, "CAD")
    store.add_nav(date(2024, 1, 3), 10.75, "USD")  # correction for the same day
    usd = store.load_nav("USD")
    assert list(usd.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03"]))
    assert list(usd) == [10.0, 10.75]
    assert list(store.load_nav("CAD")) == [14.0]
    with pytest.raises(ValueError, match="positive"):
        store.add_nav(date(2024, 1, 4), 0.0, "USD")


def test_aliases_default_to_empty(tmp_path, sample_data_dir):
    assert LocalStore(tmp_path).load_aliases() == {}
    assert LocalStore(sample_data_dir).load_aliases() == {
        "Greyhollow NF": "Greyhollow Nuclear Fuel Co"
    }
