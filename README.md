# NEPSE QuantFlow

[![Tests](https://github.com/PRATYUSH-POKHAREL/nepse-quantflow/actions/workflows/tests.yml/badge.svg)](https://github.com/PRATYUSH-POKHAREL/nepse-quantflow/actions/workflows/tests.yml)

A web app and Python engine for testing trading strategies under the Nepal Stock Exchange's fees and taxes, built to show when a good-looking result is probably luck.

**[Open the live demo](https://nepse-quantflow.onrender.com/demo)**. There is no sign-up. The first load can be slow while the server wakes up.

![Backtest page](docs/dashboard.png)

> Built-in prices are simulated. They are not real NEPSE data, and nothing here is financial advice. You can upload your own price file to test real data.

## What it does

- **Backtests** moving average, RSI, Bollinger and buy-and-hold strategies on 59 stocks, always next to simply holding.
- **Optimises** up to 64 settings on the first 70% of the dates, then scores them on the 30% they never saw.
- **Walks forward**: tunes on a year, trades the next six months, and repeats.
- **Builds custom strategies** from rules in the browser, without code.
- **Accepts your own prices** as a CSV file, private to your session.
- Also has paper portfolios, saved signal alerts, PDF and CSV export, and a beginner's guide.

## Design decisions

**No look-ahead.** A signal uses prices up to the day's close and fills at the next day's open. A test changes future prices and checks that no earlier signal moves.

**Costs that match the market.** Tiered broker commission, the SEBON fee, the DP charge and capital gains tax, each covered by tests. See [`costs.py`](quantflow/costs.py) for rates and sources.

**Honest statistics.** Each Sharpe ratio comes with a 95% range from a block bootstrap. When the range includes zero, the app says the result could be luck.

**Fast enough to be interactive.** Indicators are vectorised with pandas and NumPy, and the simulator only visits days that have a signal.

## How it fits together

| Path | What it holds |
| --- | --- |
| `quantflow/strategies.py` | Indicators, built-in strategies and the rule interpreter |
| `quantflow/engine.py` | Trade simulation and performance figures |
| `quantflow/optimize.py` | Parameter search and walk-forward testing |
| `quantflow/costs.py` | Fees and tax |
| `quantflow/data.py` | Simulated prices and CSV uploads |
| `app.py` | Flask pages, sign-in and JSON API |

## Run it

```bash
git clone https://github.com/PRATYUSH-POKHAREL/nepse-quantflow.git
cd nepse-quantflow
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
python app.py
```

Then open http://localhost:8080. Run the tests with `pytest`.

Optional environment variables: `SECRET_KEY` keeps people signed in across restarts. `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REDIRECT_URI` turn on Google sign-in.

## Limits

- One stock at a time, long only, with all the money in or out.
- No slippage or NEPSE daily price limits, which flatters results for large orders.
- Today's fee and tax rates are applied to every year.
- Guest data is lost when the server restarts.

## Author

Pratyush Pokharel, Data Science student at Chandigarh University.

Personal educational project. Please ask before using it commercially.
