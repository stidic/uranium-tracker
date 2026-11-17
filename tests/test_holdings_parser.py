from __future__ import annotations

from datetime import date

import pytest

from uranium_tracker.data.holdings import (
    HoldingsFormatError,
    parse_holdings_rows,
    read_issuer_holdings,
)


def test_percent_style_file_with_title_block_and_footnote(fixtures_dir):
    frame, as_of = read_issuer_holdings(
        fixtures_dir / "synthetic_issuer_holdings_percent_style.csv"
    )
    assert as_of == date(2025, 11, 14)
    assert list(frame["name"]) == [
        "Aldermoor Uranium Corp",
        "Brackwater Resources, Ltd.",
        "Calloway Ridge Mining Inc",
        "Cash and Cash Equivalents",
    ]
    assert list(frame["ticker"]) == ["ZZAU", "ZZBR", "ZZCR", ""]
    assert list(frame["weight"]) == [40.0, 35.0, 24.0, 1.0]
    assert list(frame["is_cash"]) == [False, False, False, True]


def test_fraction_style_file_is_scaled_to_percent(fixtures_dir):
    frame, as_of = read_issuer_holdings(
        fixtures_dir / "synthetic_issuer_holdings_fraction_style.csv"
    )
    assert as_of is None  # the file does not state a date
    assert list(frame["weight"]) == pytest.approx([50.0, 30.0, 18.0, 2.0])
    assert "Total" not in set(frame["name"])
    assert list(frame["is_cash"]) == [False, False, False, True]


def test_plain_numbers_that_are_already_percentages_are_not_scaled():
    rows = [
        ["Name", "Ticker", "Weight (%)"],
        ["Xenon Corp", "X", "60.5"],
        ["Yarrow Ltd", "Y", 39.5],
    ]
    frame, _ = parse_holdings_rows(rows)
    assert list(frame["weight"]) == [60.5, 39.5]


def test_parenthesized_weight_is_negative():
    rows = [["Security", "Weight"], ["Xenon Corp", "101.25%"], ["Net Other Assets", "(1.25%)"]]
    frame, _ = parse_holdings_rows(rows)
    assert list(frame["weight"]) == [101.25, -1.25]
    assert list(frame["is_cash"]) == [False, True]


def test_missing_header_raises():
    with pytest.raises(HoldingsFormatError, match="No header row"):
        parse_holdings_rows([["a", "b"], ["1", "2"]])


def test_header_without_rows_raises():
    with pytest.raises(HoldingsFormatError, match="no holdings rows"):
        parse_holdings_rows([["Security", "Weight"], ["", ""]])


def test_xlsx_file(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["Synthetic fund holdings as of March 31, 2025"])
    sheet.append(["Holding Name", "Ticker", "% of Net Assets"])
    sheet.append(["Xenon Corp", "X", 0.75])
    sheet.append(["Yarrow Ltd", "Y", 0.25])
    path = tmp_path / "synthetic_holdings.xlsx"
    workbook.save(path)

    frame, as_of = read_issuer_holdings(path)
    assert as_of == date(2025, 3, 31)
    assert list(frame["weight"]) == [75.0, 25.0]
