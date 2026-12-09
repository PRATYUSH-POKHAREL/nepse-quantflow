"""
NEPSE Data Handler
Streams SIMULATED daily prices for NEPSE stocks.

There is no free, official NEPSE price feed (Yahoo Finance does not carry these
stocks), so each stock gets one fixed, made-up price history. The same stock and
date always give the same price, whatever date range is asked for. To use real
prices, replace price_history() with a licensed data source.
"""

from functools import lru_cache
import zlib

import numpy as np
import pandas as pd

HISTORY_START = '2010-01-01'
HISTORY_END = '2030-12-31'

# Rough starting price levels (NPR); anything not listed starts at 500.
BASE_PRICES = {
    'NABIL': 820, 'NICA': 680, 'GBIME': 340, 'NIMB': 420,
    'SCB': 650, 'HBL': 420, 'EBL': 520, 'SANIMA': 340,
    'PRVU': 280, 'MBL': 300, 'NBL': 320, 'SBI': 380,
    'NTC': 920, 'CHCL': 580, 'API': 310, 'UPPER': 430,
    'NLIC': 2100, 'LICN': 1600, 'CIT': 2400, 'HIDCL': 320,
    'SHIVM': 560, 'UNL': 42000,
    'MNBBL': 380, 'CBBL': 1200, 'NIFRA': 290,
    'PRIN': 1800, 'IGI': 450, 'NIL': 520,
}


@lru_cache(maxsize=128)
def price_history(symbol):
    """The full simulated OHLCV history for one stock."""
    dates = pd.date_range(HISTORY_START, HISTORY_END, freq='B')
    n = len(dates)
    base = BASE_PRICES.get(symbol, 500)
    rng = np.random.default_rng(zlib.crc32(symbol.encode()))

    # Random walk with a per-stock drift and a weak pull back to the base price.
    drift = rng.choice([-0.0002, -0.0001, 0.0, 0.0001, 0.0002, 0.0003])
    returns = rng.normal(drift, 0.016, n)
    log_price = np.zeros(n)
    for i in range(1, n):
        log_price[i] = log_price[i - 1] * 0.9995 + returns[i]
    close = base * np.exp(log_price)

    open_ = np.concatenate(([base], close[:-1])) * (1 + rng.normal(0, 0.004, n))
    return pd.DataFrame({
        'Open': open_,
        'High': np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.008, n))),
        'Low': np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.008, n))),
        'Close': close,
        'Volume': rng.integers(1000, 100000, n),
    }, index=dates)


class NEPALDataHandler:
    """Data handler for a single NEPSE stock."""

    def __init__(self, symbol, start_date, end_date):
        self.symbol = symbol.upper()
        self.start = start_date
        self.end = end_date
        self.current_idx = 0
        self.data = price_history(self.symbol).loc[start_date:end_date]
        if self.data.empty:
            raise ValueError(f"No data for {self.symbol} between {start_date} and {end_date}")
        self.timestamps = self.data.index.tolist()

    @property
    def current_time(self):
        if self.current_idx < len(self.timestamps):
            return self.timestamps[self.current_idx]
        return None

    def current_bar(self):
        if self.current_idx >= len(self.data):
            return None
        row = self.data.iloc[self.current_idx]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        return row

    def bars(self, n):
        if self.current_idx < n - 1:
            return None
        return self.data.iloc[self.current_idx - n + 1:self.current_idx + 1]

    def advance(self):
        self.current_idx += 1
        return self.current_idx < len(self.timestamps)
