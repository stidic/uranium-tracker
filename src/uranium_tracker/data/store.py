"""Local file store. Every analysis command reads from here and nothing else.

Layout under the data directory::

    prices/<SYMBOL>.csv      date,close,adj_close
    holdings/<FUND>.csv      as_of,name,ticker,weight,is_cash
    nav/sput_nav.csv         date,nav_per_unit,currency
    aliases.csv              match,canonical   (optional)

A file may carry the prefix ``synthetic_`` (``prices/synthetic_URNM.csv``).
The store reads such files like any other but records that it did, and
:attr:`LocalStore.synthetic_files` lets callers label their output. Lines
starting with ``#`` are comments in every file.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from uranium_tracker.data.holdings import HOLDINGS_COLUMNS
from uranium_tracker.data.prices import PRICE_COLUMNS

SYNTHETIC_PREFIX = "synthetic_"
NAV_STEM = "sput_nav"


class DataNotFoundError(FileNotFoundError):
    """A file the command needs is not in the data directory."""


class LocalStore:
    """Read and write the CSV files in one data directory."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self._synthetic_files: set[Path] = set()

    # --- bookkeeping ---

    @property
    def synthetic_files(self) -> list[Path]:
        """Synthetic files read so far, relative to the data directory."""
        return sorted(path.relative_to(self.root) for path in self._synthetic_files)

    @property
    def used_synthetic_data(self) -> bool:
        return bool(self._synthetic_files)

    def _path(self, subdir: str, stem: str) -> Path:
        return self.root / subdir / f"{stem}.csv"

    def _find(self, subdir: str, stem: str) -> Path | None:
        """Locate ``<stem>.csv``, falling back to ``synthetic_<stem>.csv``."""
        real = self._path(subdir, stem)
        if real.exists():
            return real
        synthetic = self._path(subdir, SYNTHETIC_PREFIX + stem)
        if synthetic.exists():
            self._synthetic_files.add(synthetic)
            return synthetic
        return None

    def _require(self, subdir: str, stem: str, hint: str) -> Path:
        path = self._find(subdir, stem)
        if path is None:
            raise DataNotFoundError(f"{self._path(subdir, stem)} not found. {hint}")
        return path

    # --- prices ---

    def load_prices(self, symbol: str) -> pd.DataFrame:
        """Price history for a symbol: ``DatetimeIndex`` with ``close`` and ``adj_close``."""
        path = self._require(
            "prices", symbol.upper(), f"Run `uranium-tracker fetch {symbol.upper()}` first."
        )
        frame = pd.read_csv(path, comment="#", parse_dates=["date"], index_col="date")
        missing = set(PRICE_COLUMNS) - set(frame.columns)
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        frame = frame[PRICE_COLUMNS].astype(float).sort_index()
        return frame[~frame.index.duplicated(keep="last")]

    def save_prices(self, symbol: str, frame: pd.DataFrame, *, merge: bool = True) -> Path:
        """Write a price history. With ``merge``, new rows replace old ones by date."""
        path = self._path("prices", symbol.upper())
        if merge and path.exists():
            existing = self.load_prices(symbol)
            frame = pd.concat([existing, frame])
            frame = frame[~frame.index.duplicated(keep="last")]
        frame = frame[PRICE_COLUMNS].sort_index()
        frame.index.name = "date"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, date_format="%Y-%m-%d", float_format="%.6f")
        return path

    def available_price_symbols(self) -> list[str]:
        folder = self.root / "prices"
        if not folder.is_dir():
            return []
        return sorted({p.stem.removeprefix(SYNTHETIC_PREFIX) for p in folder.glob("*.csv")})

    # --- holdings ---

    def load_holdings(self, fund: str) -> tuple[pd.DataFrame, date]:
        """Normalized holdings for a fund and the date they are as of."""
        path = self._require(
            "holdings",
            fund.upper(),
            f"Download the issuer's holdings file and run "
            f"`uranium-tracker import-holdings {fund.upper()} <file>`.",
        )
        frame = pd.read_csv(path, comment="#", parse_dates=["as_of"], keep_default_na=False)
        missing = {"as_of", *HOLDINGS_COLUMNS} - set(frame.columns)
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        as_of = frame["as_of"].max().date()
        frame = frame[HOLDINGS_COLUMNS].copy()
        frame["weight"] = frame["weight"].astype(float)
        frame["is_cash"] = frame["is_cash"].astype(str).str.strip().str.lower().eq("true")
        return frame, as_of

    def save_holdings(self, fund: str, frame: pd.DataFrame, as_of: date) -> Path:
        path = self._path("holdings", fund.upper())
        out = frame[HOLDINGS_COLUMNS].copy()
        out.insert(0, "as_of", as_of.isoformat())
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(path, index=False)
        return path

    # --- NAV ---

    def load_nav(self, currency: str) -> pd.Series:
        """NAV per unit of the Sprott Physical Uranium Trust in one currency."""
        path = self._require("nav", NAV_STEM, "Add observations with `uranium-tracker nav-add`.")
        frame = pd.read_csv(path, comment="#", parse_dates=["date"])
        rows = frame.loc[frame["currency"].str.upper() == currency.upper()]
        if rows.empty:
            raise DataNotFoundError(f"{path} has no NAV rows in {currency.upper()}.")
        series = rows.drop_duplicates("date", keep="last").set_index("date")["nav_per_unit"]
        return series.astype(float).sort_index().rename("nav_per_unit")

    def add_nav(self, day: date, nav_per_unit: float, currency: str) -> Path:
        """Insert or replace one NAV observation."""
        if nav_per_unit <= 0:
            raise ValueError("NAV per unit must be positive.")
        path = self._path("nav", NAV_STEM)
        columns = ["date", "nav_per_unit", "currency"]
        if path.exists():
            frame = pd.read_csv(path, comment="#", dtype={"date": str})[columns]
        else:
            frame = pd.DataFrame(columns=columns)
        new_row = {
            "date": day.isoformat(),
            "nav_per_unit": nav_per_unit,
            "currency": currency.upper(),
        }
        frame = frame.loc[
            ~((frame["date"] == new_row["date"]) & (frame["currency"] == new_row["currency"]))
        ]
        frame = pd.concat([frame, pd.DataFrame([new_row])], ignore_index=True)
        frame = frame.sort_values(["date", "currency"])
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)
        return path

    # --- aliases ---

    def load_aliases(self) -> dict[str, str]:
        """Optional map used to match one security across issuers' spellings."""
        path = self._find(".", "aliases")
        if path is None:
            return {}
        frame = pd.read_csv(path, comment="#", dtype=str, keep_default_na=False)
        return dict(zip(frame["match"], frame["canonical"], strict=True))
