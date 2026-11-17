from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_DATA = Path(__file__).parent.parent / "examples" / "sample_data"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def sample_data_dir() -> Path:
    return SAMPLE_DATA


def series(values: list[float], start: str = "2024-01-01", freq: str = "D") -> pd.Series:
    """Price series on consecutive dates."""
    return pd.Series(
        [float(v) for v in values], index=pd.date_range(start, periods=len(values), freq=freq)
    )


def holdings(rows: list[tuple[str, str, float]], cash: float = 0.0) -> pd.DataFrame:
    """Normalized holdings frame from (name, ticker, weight) rows, plus optional cash."""
    frame = pd.DataFrame(rows, columns=["name", "ticker", "weight"])
    frame["is_cash"] = False
    if cash:
        frame.loc[len(frame)] = ["Cash", "", cash, True]
    return frame
