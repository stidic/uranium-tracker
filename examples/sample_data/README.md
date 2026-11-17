# Synthetic sample data

Every file in this directory is synthetic. It exists so the commands and the
report can be run without downloading anything.

- Prices and NAVs come from a seeded random number generator in
  `examples/generate_sample_data.py`. All series start near 100.
- Holdings use fictional company names and tickers (prefixed `ZZ`) with
  made-up weights.
- The real fund tickers appear only in file names, so the commands work with
  their default symbols. Nothing here describes the real funds.

Each file name starts with `synthetic_` and each file begins with a comment
line saying so. The tool detects the prefix and labels its output.

To regenerate the files:

    python examples/generate_sample_data.py
