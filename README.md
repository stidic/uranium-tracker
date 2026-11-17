# uranium-tracker

A command line tool that compares uranium and nuclear investment vehicles:

| Symbol | Vehicle |
| --- | --- |
| `SRUUF`, `U.U`, `U.UN` | Sprott Physical Uranium Trust (US OTC in USD, TSX in USD, TSX in CAD) |
| `URNM` | Sprott Uranium Miners ETF |
| `URNJ` | Sprott Junior Uranium Miners ETF |
| `NLR` | VanEck Uranium and Nuclear ETF |

It does four things:

1. Compares total return, volatility, max drawdown and correlation over selectable windows.
2. Measures holdings overlap between the ETFs: weight overlap, shared names, and the largest names unique to each fund.
3. Tracks the premium or discount of the Sprott Physical Uranium Trust's market price to its NAV per unit.
4. Writes all of the above to one self-contained HTML file with charts.

All analysis runs on local CSV files. The repository ships a synthetic sample dataset so every command works offline.

Not investment advice.

## Install

Requires Python 3.11 or newer.

```
git clone https://github.com/stidic/uranium-tracker.git
cd uranium-tracker
pip install -e .
```

Optional extras: `pip install -e ".[xlsx]"` to import holdings from `.xlsx` files, `pip install -e ".[dev]"` for pytest and ruff.

## Usage

Every command reads from a data directory, set with `--data-dir` or the `URANIUM_TRACKER_DATA` environment variable (default `./data`). The examples below use the bundled synthetic data, so the numbers shown are generated and are not market data.

### compare

```
$ uranium-tracker --data-dir examples/sample_data compare
NOTE: synthetic sample data. These numbers are generated for demonstration and are not market data.

Total return by window, as of 2025-12-31
Symbol       1M       3M       6M      YTD       1Y      MAX
------  -------  -------  -------  -------  -------  -------
SRUUF    -2.04%  -13.27%   -5.82%   +7.93%   +7.93%  +15.48%
URNM    -11.69%  -20.94%  -29.84%  -23.44%  -23.44%  +26.03%
URNJ     -4.37%  -23.00%  -22.97%  -23.74%  -23.74%  +96.50%
NLR      -1.63%   +5.05%   +0.20%   +1.56%   +1.56%  +28.96%

Risk over 1Y
Symbol       Start   Return  Annualized     Vol   Max DD        Peak      Trough
------  ----------  -------  ----------  ------  -------  ----------  ----------
SRUUF   2024-12-31   +7.93%      +7.93%  20.21%  -16.98%  2025-05-16  2025-12-31
URNM    2024-12-31  -23.44%     -23.45%  29.87%  -43.33%  2025-05-16  2025-12-30
URNJ    2024-12-31  -23.74%     -23.76%  39.57%  -40.40%  2025-05-16  2025-12-31
NLR     2024-12-31   +1.56%      +1.57%  17.66%  -17.80%  2025-05-16  2025-08-25

Correlation of daily returns over 1Y
       SRUUF  URNM  URNJ   NLR
-----  -----  ----  ----  ----
SRUUF   1.00  0.66  0.67  0.44
URNM    0.66  1.00  0.78  0.60
URNJ    0.67  0.78  1.00  0.57
NLR     0.44  0.60  0.57  1.00
```

Options:

- Positional symbols choose what to compare: `compare URNM URNJ`.
- `--windows 1M,3M,YTD,1Y,MAX` sets the return columns. A window is a count and a unit (`5D`, `2W`, `3M`, `1Y`), `YTD`, or `MAX`.
- `--window 6M` sets the window for the risk table and the correlation matrix.
- `--as-of 2025-06-30` ends every window on that date. The default is the latest date all selected symbols share.

### overlap

```
$ uranium-tracker --data-dir examples/sample_data overlap URNM URNJ
NOTE: synthetic sample data. These numbers are generated for demonstration and are not market data.

Holdings as of: URNM 2025-12-31, URNJ 2025-12-31
Weight overlap in percent (weights as reported)
       URNM   URNJ
----  -----  -----
URNM  99.2%  47.8%
URNJ  47.8%  99.5%

Pair         Overlap  Shared  Names in each
-----------  -------  ------  -------------
URNM / URNJ    47.8%       8        12 / 11

Largest shared names, URNM and URNJ
Name                          URNM    URNJ
---------------------------  -----  ------
Calloway Ridge Mining Inc    9.50%  13.00%
Dunmere Energy Fuels Inc     8.75%   8.00%
Eastvane Uranium Ltd         7.50%  12.50%
Fennick Basin Minerals Corp  5.25%  11.00%
Marrowfield Uranium Ltd      4.75%  10.50%

Largest names only in URNM
Name                                Weight
----------------------------------  ------
Aldermoor Uranium Corp              19.50%
Fictional Physical Uranium Holding  14.00%
Brackwater Resources Ltd            12.25%
Greyhollow Nuclear Fuel Co           5.00%

Largest names only in URNJ
Name                               Weight
---------------------------------  ------
Quillhaven Uranium Ltd              6.00%
Rookwood Lithium and Uranium Corp   5.50%
Saltmarsh Exploration Inc           4.50%
```

With no arguments it compares all three ETFs and adds the names held by every fund. `--top N` sets the list length. `--normalize` rescales each fund's non-cash weights to sum to 100 before comparing.

### premium

```
$ uranium-tracker --data-dir examples/sample_data premium --tail 3
NOTE: synthetic sample data. These numbers are generated for demonstration and are not market data.

SRUUF premium/discount to NAV per unit (USD)
Statistic                              Value
------------------  ------------------------
Observations                             771
Period              2023-01-02 to 2025-12-31
Latest                                -6.89%
Mean                                  -4.98%
Median                                -5.28%
Low                    -10.44% on 2025-06-16
High                    +1.35% on 2024-04-04
Days at a discount                     97.8%
Latest z-score                         -0.81
Latest percentile                       21.3

Last 3 observations
Date           Close       NAV  Premium
----------  --------  --------  -------
2025-12-29  112.0376  120.1862   -6.78%
2025-12-30  110.8922  119.2289   -6.99%
2025-12-31  110.8633  119.0713   -6.89%
```

`--symbol` picks the listing (`SRUUF`, `U.U` or `U.UN`). The NAV series in the listing's own currency is used. `--csv FILE` writes the full history.

### report

```
$ uranium-tracker --data-dir examples/sample_data report --out report.html
NOTE: synthetic sample data. These numbers are generated for demonstration and are not market data.
Wrote report.html (776 KB)
```

The report is one HTML file with inline styles and embedded PNG charts. It makes no network requests and has no JavaScript. Sections whose input files are missing are skipped with a note. `--save-charts DIR` also writes the charts as PNG files.

Two charts from the sample report:

![Growth of 100 for four symbols over one year, synthetic sample data](docs/images/synthetic_growth.png)

*Growth of 100 over one year. Synthetic sample data, not market data.*

![Premium or discount to NAV over time, synthetic sample data](docs/images/synthetic_premium.png)

*Premium/discount to NAV. Synthetic sample data, not market data.*

## Data

### Layout

```
data/
  prices/<SYMBOL>.csv     date,close,adj_close
  holdings/<FUND>.csv     as_of,name,ticker,weight,is_cash
  nav/sput_nav.csv        date,nav_per_unit,currency
  aliases.csv             match,canonical        (optional)
```

Analysis commands only read these files. Getting data into them is a separate step, so the analytics never depend on a network call and any source that can produce these columns will work.

A file named with the prefix `synthetic_` (for example `prices/synthetic_URNM.csv`) is read when the plain file is absent. When any synthetic file is read, the CLI prints a note and the report says so in its title, header, chart titles and footer.

### Prices

```
uranium-tracker fetch                      # SRUUF URNM URNJ NLR, last five years, from Yahoo
uranium-tracker fetch U.UN --start 2021-07-19
uranium-tracker fetch URNM URNJ NLR --source stooq
```

| Source | What it is | Notes |
| --- | --- | --- |
| `yahoo` | Yahoo Finance chart endpoint, `query1.finance.yahoo.com/v8/finance/chart/<symbol>` | Public but unofficial. Provides close and adjusted close. Can change or rate limit without notice. |
| `stooq` | Stooq daily CSV download, `stooq.com/q/d/l/` | Needs an API key in `STOOQ_API_KEY`. Configured for the three US-listed ETFs only. Provides one close series, stored as both `close` and `adj_close`. |

`close` is the unadjusted close and is used for premium/discount. `adj_close` is adjusted for splits and distributions and is used for returns. New downloads are merged into the existing file by date.

To add a source, write a class with a `name` and a `fetch(instrument, start, end)` method that returns a frame with `close` and `adj_close` columns, and register it in `FETCHERS` in `src/uranium_tracker/data/prices.py`. Fetchers take their HTTP function as a constructor argument, which is how the tests run them without a network.

### Holdings

Issuers publish daily holdings on each fund's web page with a download link. There is no fetcher for these: the download URLs are not documented and the files are small and change slowly. Download the file and import it:

```
uranium-tracker import-holdings URNM ~/Downloads/urnm-holdings.csv
uranium-tracker import-holdings NLR ~/Downloads/nlr-holdings.xlsx --as-of 2025-11-14
```

The importer finds the header row by looking for a security name column and a weight column, so title lines above the table and footnotes below it are ignored. It recognizes common header spellings (`Security`, `Holding Name`, `Symbol`, `Ticker`, `Weight`, `% of Net Assets` and similar; the full list is in `src/uranium_tracker/data/holdings.py`). Weights given as fractions are converted to percentages. Rows that look like cash, currency or other net assets are flagged and excluded from overlap. The as-of date is read from an "as of" line when the file has one, otherwise pass `--as-of`.

### NAV per unit

Sprott shows the trust's latest NAV per unit on the trust's web page, in USD and in CAD. The page has no downloadable history, so the history is built up locally, one observation at a time:

```
uranium-tracker nav-add --date <YYYY-MM-DD> --nav <NAV per unit> --currency USD
```

Running the command again for the same date and currency replaces the earlier value. A NAV history from any other source can be saved directly as `nav/sput_nav.csv`.

### Matching names across funds

Issuers report the same company under different tickers (different listings) and spell names differently. Holdings are matched on a normalized name: uppercased, punctuation removed, legal-form words such as `CORP`, `INC`, `LTD` and `PLC` dropped. For cases that still do not match, add a row to `aliases.csv`:

```
match,canonical
Greyhollow NF,Greyhollow Nuclear Fuel Co
ZZGH US,Greyhollow Nuclear Fuel Co
```

`match` can be a ticker or a name as reported.

## How each metric is computed

`P` is the adjusted close unless stated otherwise.

| Metric | Formula |
| --- | --- |
| Total return | `P_end / P_start - 1`. `P_start` is the last close on or before the window's start date (for `YTD`, the last close of the prior year). If the history does not reach back to the start date the result is `n/a`. |
| Annualized return | `(P_end / P_start) ^ (365.25 / D) - 1`, where `D` is the number of calendar days between the two closes. |
| Daily return | `r_t = P_t / P_(t-1) - 1` |
| Volatility | `stdev(r) * sqrt(252)`, using the sample standard deviation (`n - 1` denominator). |
| Drawdown | `DD_t = P_t / max(P_0 .. P_t) - 1` |
| Max drawdown | `min(DD_t)` over the window. The peak is the date of the highest close before the trough. |
| Correlation | Pearson correlation of daily returns, computed only on dates where every selected symbol has a price, so each return spans the same interval for every symbol. |
| Weight overlap | `sum over shared names of min(w_a, w_b)`, with `w` in percent of net assets. 0 means no shared names, 100 means identical portfolios. Cash rows are excluded. Multiple lines for one company are summed first. |
| Premium/discount | `close_t / NAV_t - 1` using the unadjusted close, on dates that have both a close and a NAV in the same currency. Negative is a discount. No values are forward-filled. |
| Premium z-score | `(latest - mean) / stdev` over the full premium history. |
| Premium percentile | Share of observations less than or equal to the latest one. |

## Limitations

- The Yahoo endpoint is unofficial. If it changes, `fetch --source yahoo` fails and the parser needs updating.
- The live fetchers are tested against synthetic payloads shaped like the real responses. The test suite never calls the real endpoints.
- The holdings importer is built around common issuer layouts. A file with unusual headers may need a new alias in `_COLUMN_ALIASES`.
- Name matching is heuristic. Check the shared and unique lists for near-duplicates and add aliases where needed. No ISIN or FIGI mapping is used.
- Overlap does not look through fund holdings. A fund that holds units of the physical trust shows that as one line.
- Funds publish holdings on different dates. The as-of date of each file is printed, and comparing files from different dates mixes real overlap with drift.
- `SRUUF` trades over the counter in the US, while Sprott reports NAV and premium/discount against the trust's TSX listings. The OTC close and the NAV are not from the same venue or the same instant. `U.U` against the USD NAV is the like-for-like comparison.
- Comparing symbols in different currencies (`U.UN` in CAD with the USD symbols) mixes currency moves into returns. The tool does not convert currencies.
- Volatility assumes 252 trading days and does not adjust for autocorrelation. Short windows give noisy estimates.
- NAV history has to be collected by the user.

## Development

```
pip install -e ".[dev,xlsx]"
pytest
ruff check .
ruff format --check .
```

Tests run offline against `tests/fixtures/` and `examples/sample_data/`. All fixture and sample files are synthetic. The analytics tests use small inputs whose expected values are worked out in comments next to each assertion.

Project layout:

```
src/uranium_tracker/
  instruments.py        symbols, currencies, vendor tickers
  analytics/            pure functions: returns, risk, overlap, premium
  data/                 local store, price fetchers, holdings importer
  summary.py            builds the tables shown by the CLI and the report
  report/               charts and the HTML report
  cli.py                argument parsing and commands
```

## License

MIT. See [LICENSE](LICENSE).

Fund names and tickers belong to their issuers. This project is not affiliated with Sprott or VanEck.
