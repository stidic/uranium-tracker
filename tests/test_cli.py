"""End-to-end runs of the CLI against the fixture and sample data directories."""

from __future__ import annotations

import re
import shutil

import pytest

from uranium_tracker.cli import SYNTHETIC_NOTE, main


def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_compare_on_fixture_data(capsys, fixtures_dir):
    code, out, _ = run(
        capsys, "--data-dir", str(fixtures_dir / "data"), "compare", "SRUUF", "--windows", "MAX",
        "--window", "MAX",
    )  # fmt: skip
    assert code == 0
    assert out.startswith(SYNTHETIC_NOTE)
    # Fixture closes run 9, 10, 11, 12: +33.33%, never below a prior peak.
    assert "+33.33%" in out
    assert "as of 2024-01-04" in out


def test_overlap_on_fixture_data(capsys, fixtures_dir):
    code, out, _ = run(capsys, "--data-dir", str(fixtures_dir / "data"), "overlap", "URNM", "URNJ")
    assert code == 0
    # Xenon min(50, 20) + Yarrow min(30, 40) = 50.
    assert re.search(r"^URNM / URNJ\s+50\.0%\s+2\s+3 / 3$", out, re.MULTILINE)
    assert "Zephyr Test Inc" in out
    assert "Willow Test Plc" in out


def test_premium_on_fixture_data(capsys, fixtures_dir, tmp_path):
    csv_path = tmp_path / "premium.csv"
    code, out, _ = run(
        capsys, "--data-dir", str(fixtures_dir / "data"), "premium", "--csv", str(csv_path)
    )
    assert code == 0
    # Closes 9, 10, 11 against a NAV of 10 on the three shared dates.
    assert re.search(r"^Observations\s+3$", out, re.MULTILINE)
    assert re.search(r"^2024-01-03\s+11\.0000\s+10\.0000\s+\+10\.00%$", out, re.MULTILINE)
    assert csv_path.read_text().splitlines()[0] == "date,price,nav,premium"


def test_commands_run_on_sample_data(capsys, sample_data_dir):
    for command in ("compare", "overlap", "premium"):
        code, out, err = run(capsys, "--data-dir", str(sample_data_dir), command)
        assert code == 0, err
        assert out.startswith(SYNTHETIC_NOTE)


def test_report_on_sample_data(capsys, sample_data_dir, tmp_path):
    out_file = tmp_path / "report.html"
    charts_dir = tmp_path / "charts"
    code, _, err = run(
        capsys, "--data-dir", str(sample_data_dir), "report", "--out", str(out_file),
        "--save-charts", str(charts_dir),
    )  # fmt: skip
    assert code == 0, err
    html = out_file.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert html.count("data:image/png;base64,") == 4
    assert "Section skipped" not in html
    # Synthetic data is labeled in the title, the header notice and the footer.
    assert "<title>Uranium vehicles report (synthetic sample data)</title>" in html
    assert html.count("This report was built from synthetic sample data.") == 2
    # Self-contained: no external scripts, stylesheets or images.
    assert "http://" not in html
    assert "https://" not in html
    assert "<script" not in html
    assert sorted(p.name for p in charts_dir.iterdir()) == [
        "synthetic_drawdown.png",
        "synthetic_growth.png",
        "synthetic_premium.png",
        "synthetic_price_nav.png",
    ]


def test_report_skips_sections_with_missing_data(capsys, sample_data_dir, tmp_path):
    data = tmp_path / "data"
    shutil.copytree(sample_data_dir / "prices", data / "prices")
    out_file = tmp_path / "report.html"
    code, _, _ = run(capsys, "--data-dir", str(data), "report", "--out", str(out_file))
    assert code == 0
    html = out_file.read_text(encoding="utf-8")
    assert html.count("Section skipped") == 2  # holdings and NAV are missing
    assert html.count("data:image/png;base64,") == 2


def test_import_holdings_then_overlap(capsys, fixtures_dir, tmp_path):
    data = str(tmp_path)
    code, out, _ = run(
        capsys, "--data-dir", data, "import-holdings", "URNM",
        str(fixtures_dir / "synthetic_issuer_holdings_percent_style.csv"),
    )  # fmt: skip
    assert code == 0
    assert "3 securities, 1 cash rows, weights sum to 100.00%, as of 2025-11-14" in out

    fraction_file = str(fixtures_dir / "synthetic_issuer_holdings_fraction_style.csv")
    code, _, err = run(capsys, "--data-dir", data, "import-holdings", "NLR", fraction_file)
    assert code == 2
    assert "--as-of" in err
    code, _, _ = run(
        capsys, "--data-dir", data, "import-holdings", "NLR", fraction_file, "--as-of", "2025-11-14"
    )
    assert code == 0

    code, out, _ = run(capsys, "--data-dir", data, "overlap", "URNM", "NLR")
    assert code == 0
    assert SYNTHETIC_NOTE not in out  # imported files are not marked synthetic
    # Aldermoor: min(40, 30) = 30, matched despite different spelling and ticker.
    assert re.search(r"^URNM / NLR\s+30\.0%", out, re.MULTILINE)


def test_nav_add_then_premium(capsys, sample_data_dir, tmp_path):
    data = tmp_path / "data"
    shutil.copytree(sample_data_dir / "prices", data / "prices")
    code, out, _ = run(
        capsys, "--data-dir", str(data), "nav-add", "--date", "2025-12-31", "--nav", "100"
    )
    assert code == 0
    assert "Recorded NAV 100.0 USD for 2025-12-31" in out
    code, out, _ = run(capsys, "--data-dir", str(data), "premium", "--tail", "0")
    assert code == 0
    assert re.search(r"^Observations\s+1$", out, re.MULTILINE)


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["compare", "NOPE"], "Unknown symbol 'NOPE'"),
        (["compare", "--window", "1Q"], "Invalid window"),
        (["overlap", "URNM"], "at least two funds"),
        (["premium"], "not found"),
    ],
)
def test_errors_exit_with_code_2(capsys, tmp_path, sample_data_dir, argv, message):
    data = tmp_path if argv == ["premium"] else sample_data_dir
    code, _, err = run(capsys, "--data-dir", str(data), *argv)
    assert code == 2
    assert message in err


def test_fetch_reports_failures_without_network(capsys, tmp_path, monkeypatch):
    from uranium_tracker.data import prices
    from uranium_tracker.data.http import FetchError

    def refuse(url: str) -> bytes:
        raise FetchError("network disabled in tests")

    monkeypatch.setitem(prices.FETCHERS, "yahoo", lambda: prices.YahooChartFetcher(http_get=refuse))
    code, _, err = run(capsys, "--data-dir", str(tmp_path), "fetch", "URNM")
    assert code == 1
    assert "URNM: failed (network disabled in tests)" in err
    assert not (tmp_path / "prices").exists()
