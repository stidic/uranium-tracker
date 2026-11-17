from __future__ import annotations

import pytest

from tests.conftest import holdings
from uranium_tracker.analytics.overlap import (
    assign_keys,
    common_holdings,
    normalize_name,
    overlap_matrix,
    pair_overlap,
    unique_holdings,
)

FUND_A = holdings([("Xenon Corp", "X", 50), ("Yarrow Ltd", "Y", 30), ("Zephyr Inc", "Z", 20)])
FUND_B = holdings([("Xenon Corp", "X", 20), ("Yarrow Ltd", "Y", 40), ("Willow Plc", "W", 40)])
FUND_C = holdings([("Yarrow Ltd", "Y", 10), ("Vesper SA", "V", 90)])


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Borealis Uranium Corp.", "BOREALIS URANIUM"),
        ("BOREALIS URANIUM CORPORATION", "BOREALIS URANIUM"),
        ("Borealis  Uranium, Inc", "BOREALIS URANIUM"),
        ("Smith & Jones Ltd", "SMITH AND JONES"),
        ("The Company Ltd", "THE COMPANY LTD"),  # nothing left after stripping: keep all tokens
    ],
)
def test_normalize_name(raw, expected):
    assert normalize_name(raw) == expected


def test_pair_overlap_is_sum_of_minimum_weights():
    # Shared: Xenon min(50, 20) = 20 and Yarrow min(30, 40) = 30. Total 50.
    result = pair_overlap("A", FUND_A, "B", FUND_B)
    assert result.weight_overlap == pytest.approx(50.0)
    assert result.shared_count == 2
    assert (result.count_a, result.count_b) == (3, 3)
    assert list(result.shared["name"]) == ["Yarrow Ltd", "Xenon Corp"]  # sorted by min weight
    assert list(result.shared["min_weight"]) == [30.0, 20.0]


def test_pair_overlap_is_symmetric():
    forward = pair_overlap("A", FUND_A, "B", FUND_B).weight_overlap
    backward = pair_overlap("B", FUND_B, "A", FUND_A).weight_overlap
    assert forward == pytest.approx(backward)


def test_identical_funds_overlap_fully_and_disjoint_funds_not_at_all():
    assert pair_overlap("A", FUND_A, "A2", FUND_A).weight_overlap == pytest.approx(100.0)
    disjoint = holdings([("Quartz Co", "Q", 100)])
    result = pair_overlap("A", FUND_A, "Q", disjoint)
    assert result.weight_overlap == 0.0
    assert result.shared.empty


def test_cash_is_excluded_and_normalize_rescales():
    with_cash = holdings([("Xenon Corp", "X", 45), ("Yarrow Ltd", "Y", 45)], cash=10)
    other = holdings([("Xenon Corp", "X", 100)], cash=0)
    cash_only_match = holdings([("Other Co", "O", 90)], cash=10)

    # As reported: min(45, 100) = 45. Cash rows never match each other.
    assert pair_overlap("A", with_cash, "B", other).weight_overlap == pytest.approx(45.0)
    assert pair_overlap("A", with_cash, "C", cash_only_match).weight_overlap == 0.0
    # Normalized: 45 / 90 = 50% of the non-cash portfolio.
    normalized = pair_overlap("A", with_cash, "B", other, normalize=True)
    assert normalized.weight_overlap == pytest.approx(50.0)


def test_names_match_across_spelling_and_listing_differences():
    a = holdings([("Xenon Test Corp", "ZZX", 50)])
    b = holdings([("XENON TEST CORPORATION", "ZZX CN", 20)])
    assert pair_overlap("A", a, "B", b).weight_overlap == pytest.approx(20.0)


def test_alias_map_matches_by_name_or_ticker():
    a = holdings([("Greyhollow Nuclear Fuel Co", "ZZGH", 30)])
    b = holdings([("Greyhollow NF", "ZZGH US", 10)])
    assert pair_overlap("A", a, "B", b).weight_overlap == 0.0

    by_name = {"Greyhollow NF": "Greyhollow Nuclear Fuel Co"}
    by_ticker = {"zzgh us": "Greyhollow Nuclear Fuel Co"}
    for aliases in (by_name, by_ticker):
        result = pair_overlap("A", assign_keys(a, aliases), "B", assign_keys(b, aliases))
        assert result.weight_overlap == pytest.approx(10.0)


def test_duplicate_lines_of_one_issuer_are_summed():
    two_lines = holdings([("Xenon Corp", "X", 10), ("Xenon Corp.", "X CN", 15)])
    other = holdings([("Xenon Corp", "X", 40)])
    assert pair_overlap("A", two_lines, "B", other).weight_overlap == pytest.approx(25.0)


def test_overlap_matrix():
    matrix = overlap_matrix({"A": FUND_A, "B": FUND_B, "C": FUND_C})
    assert matrix.loc["A", "B"] == pytest.approx(50.0)
    assert matrix.loc["B", "A"] == pytest.approx(50.0)
    assert matrix.loc["A", "C"] == pytest.approx(10.0)  # Yarrow min(30, 10)
    assert matrix.loc["B", "C"] == pytest.approx(10.0)  # Yarrow min(40, 10)
    assert matrix.loc["C", "C"] == pytest.approx(100.0)


def test_common_holdings_across_three_funds():
    common = common_holdings({"A": FUND_A, "B": FUND_B, "C": FUND_C})
    assert list(common["name"]) == ["Yarrow Ltd"]
    row = common.iloc[0]
    assert (row["A"], row["B"], row["C"], row["min_weight"]) == (30.0, 40.0, 10.0, 10.0)


def test_unique_holdings_per_fund():
    unique = unique_holdings({"A": FUND_A, "B": FUND_B, "C": FUND_C})
    assert list(unique["A"]["name"]) == ["Zephyr Inc"]
    assert list(unique["B"]["name"]) == ["Willow Plc"]
    assert list(unique["C"]["name"]) == ["Vesper SA"]
    assert unique["C"]["weight"].iloc[0] == 90.0


def test_unique_holdings_respects_top():
    big = holdings([(f"Name {i}", f"N{i}", float(i)) for i in range(1, 8)])
    unique = unique_holdings({"BIG": big, "A": FUND_A}, top=3)
    assert list(unique["BIG"]["weight"]) == [7.0, 6.0, 5.0]
