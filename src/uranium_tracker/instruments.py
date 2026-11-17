"""Registry of the instruments the tool knows about.

Only static identifiers live here (tickers, listing currency, vendor symbols).
Nothing in this module is market data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    """A tradable listing of a fund or trust."""

    symbol: str
    name: str
    kind: str  # "physical_trust" or "etf"
    currency: str
    yahoo_symbol: str
    stooq_symbol: str | None = None


_INSTRUMENTS = (
    Instrument(
        symbol="SRUUF",
        name="Sprott Physical Uranium Trust (US OTC, USD)",
        kind="physical_trust",
        currency="USD",
        yahoo_symbol="SRUUF",
    ),
    Instrument(
        symbol="U.U",
        name="Sprott Physical Uranium Trust (TSX, USD)",
        kind="physical_trust",
        currency="USD",
        yahoo_symbol="U-U.TO",
    ),
    Instrument(
        symbol="U.UN",
        name="Sprott Physical Uranium Trust (TSX, CAD)",
        kind="physical_trust",
        currency="CAD",
        yahoo_symbol="U-UN.TO",
    ),
    Instrument(
        symbol="URNM",
        name="Sprott Uranium Miners ETF",
        kind="etf",
        currency="USD",
        yahoo_symbol="URNM",
        stooq_symbol="urnm.us",
    ),
    Instrument(
        symbol="URNJ",
        name="Sprott Junior Uranium Miners ETF",
        kind="etf",
        currency="USD",
        yahoo_symbol="URNJ",
        stooq_symbol="urnj.us",
    ),
    Instrument(
        symbol="NLR",
        name="VanEck Uranium and Nuclear ETF",
        kind="etf",
        currency="USD",
        yahoo_symbol="NLR",
        stooq_symbol="nlr.us",
    ),
)

INSTRUMENTS: dict[str, Instrument] = {i.symbol: i for i in _INSTRUMENTS}

#: Symbols compared by default. All four are quoted in USD.
DEFAULT_SYMBOLS: tuple[str, ...] = ("SRUUF", "URNM", "URNJ", "NLR")

#: ETFs with published holdings.
ETF_SYMBOLS: tuple[str, ...] = ("URNM", "URNJ", "NLR")

#: Listings of the Sprott Physical Uranium Trust, usable for premium/discount.
TRUST_SYMBOLS: tuple[str, ...] = ("SRUUF", "U.U", "U.UN")


def get_instrument(symbol: str) -> Instrument:
    """Look up an instrument by symbol, case-insensitively."""
    key = symbol.strip().upper()
    try:
        return INSTRUMENTS[key]
    except KeyError:
        known = ", ".join(INSTRUMENTS)
        raise KeyError(f"Unknown symbol {symbol!r}. Known symbols: {known}") from None
