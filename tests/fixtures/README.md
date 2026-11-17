# Test fixtures

Every file in this directory is synthetic. The values are made up so the
expected results can be checked by hand, and the company names and tickers are
fictional. Nothing here is market data.

| File | Purpose |
| --- | --- |
| `synthetic_yahoo_chart_response.json` | Payload shaped like a Yahoo chart response, including a null close |
| `synthetic_stooq_daily.csv` | Payload shaped like a Stooq daily CSV download |
| `synthetic_issuer_holdings_percent_style.csv` | Issuer-style holdings file with a title block, percent signs and footnotes |
| `synthetic_issuer_holdings_fraction_style.csv` | Issuer-style holdings file with weights as fractions |
| `data/` | A small data directory in the layout the local store reads |
