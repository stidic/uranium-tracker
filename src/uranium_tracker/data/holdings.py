"""Parse holdings files downloaded from fund issuers into one normalized shape.

Issuer files differ in column names, carry title or "as of" lines above the
header, and end with footnotes. The parser does not assume a fixed layout. It
finds the header row by looking for a name-like and a weight-like column, maps
known column names onto the normalized ones, and skips rows that are not
holdings.

Normalized columns:

``name``     security name as reported
``ticker``   ticker or symbol as reported (may be empty)
``weight``   percent of net assets (12.5 means 12.5%)
``is_cash``  True for cash, currency and "other assets" rows
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

HOLDINGS_COLUMNS = ["name", "ticker", "weight", "is_cash"]

_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "name": (
        "security", "security name", "holding", "holding name", "holdings", "name",
        "company", "company name", "description", "security description",
    ),
    "ticker": ("symbol", "ticker", "holding ticker", "ticker symbol", "identifier"),
    "weight": (
        "weight", "weight (%)", "weight %", "% weight", "weighting", "% of net assets",
        "% of net asset", "% net assets", "net assets (%)", "% of fund", "% of total net assets",
        "market value (%)", "% market value", "portfolio weight",
    ),
}  # fmt: skip

_CASH_RE = re.compile(
    r"\b(cash|money market|other assets|net other|other/cash|u\.?s\.? dollars?"
    r"|canadian dollars?|currency|receivables?|payables?)\b",
    re.IGNORECASE,
)
_AS_OF_RE = re.compile(
    r"as of[:\s]+(\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|[A-Za-z]+\.? \d{1,2},? \d{4})",
    re.IGNORECASE,
)
_DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y")


class HoldingsFormatError(ValueError):
    """The file does not look like a holdings table."""


def _clean_header(cell: object) -> str:
    return re.sub(r"\s+", " ", str(cell or "").replace("﻿", "")).strip().lower()


def _map_header(row: list[object]) -> dict[str, int] | None:
    """Map normalized column names to positions, or None if this is not a header row."""
    cells = [_clean_header(cell) for cell in row]
    mapping: dict[str, int] = {}
    for field, aliases in _COLUMN_ALIASES.items():
        for position, cell in enumerate(cells):
            if cell in aliases:
                mapping[field] = position
                break
    return mapping if {"name", "weight"} <= mapping.keys() else None


def _parse_weight(cell: object) -> tuple[float | None, bool]:
    """Return (value, had_percent_sign). ``(1.25)`` is read as -1.25."""
    if cell is None:
        return None, False
    if isinstance(cell, int | float):
        return (None, False) if pd.isna(cell) else (float(cell), False)
    text = str(cell).strip()
    had_percent = "%" in text
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace("%", "").replace(",", "").strip()
    try:
        value = float(text)
    except ValueError:
        return None, False
    return (-value if negative else value), had_percent


def _parse_date(text: str) -> date | None:
    cleaned = text.replace(".", "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def find_as_of_date(rows: list[list[object]]) -> date | None:
    """Look for an "as of <date>" phrase anywhere in the given rows."""
    for row in rows:
        match = _AS_OF_RE.search(" ".join(str(cell) for cell in row if cell is not None))
        if match:
            parsed = _parse_date(match.group(1))
            if parsed:
                return parsed
    return None


def parse_holdings_rows(rows: list[list[object]]) -> tuple[pd.DataFrame, date | None]:
    """Turn raw spreadsheet rows into normalized holdings and an as-of date if found."""
    header_index, mapping = None, None
    for index, row in enumerate(rows):
        mapping = _map_header(row)
        if mapping:
            header_index = index
            break
    if header_index is None or mapping is None:
        raise HoldingsFormatError(
            "No header row found. Expected a security name column and a weight column."
        )

    records: list[dict[str, object]] = []
    saw_percent_sign = False
    for row in rows[header_index + 1 :]:

        def cell(field: str, row: list[object] = row) -> object:
            position = mapping.get(field)
            return row[position] if position is not None and position < len(row) else None

        name = str(cell("name") or "").strip()
        weight, had_percent = _parse_weight(cell("weight"))
        if not name or weight is None:
            continue  # blank lines, section labels, totals without a name, footnotes
        if name.lower() in {"total", "totals", "grand total"}:
            continue
        saw_percent_sign = saw_percent_sign or had_percent
        ticker = str(cell("ticker") or "").strip()
        ticker = "" if ticker in {"-", "--", "N/A", "n/a"} else ticker
        records.append(
            {
                "name": name,
                "ticker": ticker,
                "weight": weight,
                "is_cash": bool(_CASH_RE.search(name)),
            }
        )

    if not records:
        raise HoldingsFormatError("Header row found but no holdings rows below it.")
    frame = pd.DataFrame.from_records(records, columns=HOLDINGS_COLUMNS)
    # Weights are stored as percentages. A file whose weights carry no percent
    # sign and sum to about 1 is reporting fractions, so scale it.
    if not saw_percent_sign and frame["weight"].sum() <= 1.5:
        frame["weight"] = frame["weight"] * 100.0
    return frame, find_as_of_date(rows[: header_index + 1])


def _read_rows(path: Path) -> list[list[object]]:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        try:
            import openpyxl
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise HoldingsFormatError(
                'Reading .xlsx needs openpyxl. Install with: pip install "uranium-tracker[xlsx]"'
            ) from exc
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.worksheets[0]
        return [list(row) for row in sheet.iter_rows(values_only=True)]
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [list(row) for row in csv.reader(handle)]


def read_issuer_holdings(path: str | Path) -> tuple[pd.DataFrame, date | None]:
    """Read an issuer holdings download (.csv, or .xlsx with the ``xlsx`` extra)."""
    return parse_holdings_rows(_read_rows(Path(path)))
