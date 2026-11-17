"""Holdings overlap between funds.

Inputs are normalized holdings frames (see ``uranium_tracker.data.holdings``)
with at least the columns ``name``, ``ticker``, ``weight`` (percent of net
assets) and ``is_cash``.

Matching the same company across issuers is the hard part. Issuers report
different listings of one company under different tickers and SEDOLs, and
spell names differently. Each holding gets a matching key from, in order:

1. the alias map, if the holding's ticker or normalized name is listed in it;
2. the normalized company name.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations

import pandas as pd

# Legal-form and share-class words that carry no identity.
_SUFFIX_TOKENS = frozenset(
    {
        "CORP", "CORPORATION", "INC", "INCORPORATED", "LTD", "LIMITED", "PLC", "CO",
        "COMPANY", "SA", "NV", "AG", "SE", "AB", "ASA", "JSC", "LLC", "LP", "THE",
        "ADR", "GDR", "REG", "CLASS", "CL", "ORD", "SHS", "COM", "NPV",
    }
)  # fmt: skip
_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


def normalize_name(name: str) -> str:
    """Reduce a security name to a comparable key.

    Uppercases, strips punctuation, and drops legal-form words, so that
    ``"Borealis Uranium Corp."`` and ``"BOREALIS URANIUM CORPORATION"`` match.
    """
    tokens = _NON_ALNUM.sub(" ", str(name).upper().replace("&", " AND ")).split()
    kept = [t for t in tokens if t not in _SUFFIX_TOKENS]
    return " ".join(kept or tokens)


def assign_keys(holdings: pd.DataFrame, aliases: Mapping[str, str] | None = None) -> pd.DataFrame:
    """Return a copy of ``holdings`` with a ``key`` column used for matching.

    ``aliases`` maps a ticker or a security name to a canonical key. Lookups are
    case-insensitive; names are compared after :func:`normalize_name`.
    """
    alias_lookup: dict[str, str] = {}
    for match, canonical in (aliases or {}).items():
        target = normalize_name(canonical)
        alias_lookup[str(match).strip().upper()] = target
        alias_lookup[normalize_name(match)] = target

    def key_for(row: pd.Series) -> str:
        ticker = str(row.get("ticker") or "").strip().upper()
        normalized = normalize_name(row["name"])
        if ticker and ticker in alias_lookup:
            return alias_lookup[ticker]
        return alias_lookup.get(normalized, normalized)

    out = holdings.copy()
    out["key"] = out.apply(key_for, axis=1)
    return out


def _weights_by_key(holdings: pd.DataFrame, normalize: bool) -> pd.Series:
    """Collapse a fund to one weight per key, excluding cash rows."""
    if "key" not in holdings.columns:
        holdings = assign_keys(holdings)
    securities = holdings.loc[~holdings["is_cash"].astype(bool)]
    weights = securities.groupby("key", sort=False)["weight"].sum()
    if normalize:
        total = weights.sum()
        if total > 0:
            weights = weights / total * 100.0
    return weights


def _names_by_key(holdings: pd.DataFrame) -> pd.Series:
    if "key" not in holdings.columns:
        holdings = assign_keys(holdings)
    return holdings.drop_duplicates("key").set_index("key")["name"]


@dataclass(frozen=True)
class PairOverlap:
    """Overlap between two funds."""

    fund_a: str
    fund_b: str
    weight_overlap: float  # percent, sum of min(w_a, w_b) over shared names
    shared_count: int
    count_a: int
    count_b: int
    shared: pd.DataFrame  # columns: name, weight_a, weight_b, min_weight


def pair_overlap(
    fund_a: str,
    holdings_a: pd.DataFrame,
    fund_b: str,
    holdings_b: pd.DataFrame,
    *,
    normalize: bool = False,
) -> PairOverlap:
    """Weight overlap of two funds: ``sum over shared names of min(w_a, w_b)``.

    The result is in percent. 0 means no shared names; 100 means identical
    portfolios. With ``normalize=True`` each fund's non-cash weights are
    rescaled to sum to 100 first, which removes the effect of cash balances.
    """
    weights_a = _weights_by_key(holdings_a, normalize)
    weights_b = _weights_by_key(holdings_b, normalize)
    shared_keys = weights_a.index.intersection(weights_b.index)
    names = _names_by_key(holdings_a)

    shared = pd.DataFrame(
        {
            "name": names.reindex(shared_keys),
            "weight_a": weights_a.reindex(shared_keys),
            "weight_b": weights_b.reindex(shared_keys),
        }
    )
    shared["min_weight"] = shared[["weight_a", "weight_b"]].min(axis=1)
    shared = shared.sort_values("min_weight", ascending=False)
    shared.index.name = "key"

    return PairOverlap(
        fund_a=fund_a,
        fund_b=fund_b,
        weight_overlap=float(shared["min_weight"].sum()),
        shared_count=len(shared_keys),
        count_a=len(weights_a),
        count_b=len(weights_b),
        shared=shared,
    )


def overlap_matrix(funds: Mapping[str, pd.DataFrame], *, normalize: bool = False) -> pd.DataFrame:
    """Symmetric matrix of pairwise weight overlap (percent).

    The diagonal is each fund's overlap with itself, which is its total non-cash
    weight (100 when ``normalize=True``).
    """
    labels = list(funds)
    matrix = pd.DataFrame(0.0, index=labels, columns=labels)
    for label in labels:
        matrix.loc[label, label] = float(_weights_by_key(funds[label], normalize).sum())
    for a, b in combinations(labels, 2):
        value = pair_overlap(a, funds[a], b, funds[b], normalize=normalize).weight_overlap
        matrix.loc[a, b] = value
        matrix.loc[b, a] = value
    return matrix


def common_holdings(funds: Mapping[str, pd.DataFrame], *, normalize: bool = False) -> pd.DataFrame:
    """Names held by every fund, with one weight column per fund.

    Sorted by the smallest weight across funds, largest first.
    """
    labels = list(funds)
    weights = {label: _weights_by_key(frame, normalize) for label, frame in funds.items()}
    keys = weights[labels[0]].index
    for label in labels[1:]:
        keys = keys.intersection(weights[label].index)
    table = pd.DataFrame({label: weights[label].reindex(keys) for label in labels})
    table.insert(0, "name", _names_by_key(funds[labels[0]]).reindex(keys))
    table["min_weight"] = table[labels].min(axis=1)
    table.index.name = "key"
    return table.sort_values("min_weight", ascending=False)


def unique_holdings(
    funds: Mapping[str, pd.DataFrame], *, top: int | None = 5, normalize: bool = False
) -> dict[str, pd.DataFrame]:
    """For each fund, the names held by none of the other funds, largest first."""
    weights = {label: _weights_by_key(frame, normalize) for label, frame in funds.items()}
    result: dict[str, pd.DataFrame] = {}
    for label, frame in funds.items():
        others: set[str] = set()
        for other_label, other_weights in weights.items():
            if other_label != label:
                others.update(other_weights.index)
        own = weights[label]
        unique = own.loc[[key for key in own.index if key not in others]]
        table = pd.DataFrame(
            {"name": _names_by_key(frame).reindex(unique.index), "weight": unique}
        ).sort_values("weight", ascending=False)
        table.index.name = "key"
        result[label] = table if top is None else table.head(top)
    return result
