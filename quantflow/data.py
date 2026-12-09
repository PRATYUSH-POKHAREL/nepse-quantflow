"""Price data: simulated histories for NEPSE stocks, plus CSV files a user uploads.

NEPSE price data is licensed, so the app ships with one fixed, made-up history per
stock. The same stock and date always give the same price. Users can test real
prices by uploading their own file.
"""

import io
import os
import re
import zlib
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import numpy as np
import pandas as pd

NPT = timezone(timedelta(hours=5, minutes=45))
HISTORY_START = '2010-01-01'
HISTORY_END = '2035-12-31'
UPLOAD_PREFIX = 'MY-'
MIN_ROWS, MAX_ROWS, MAX_FILES = 60, 10_000, 10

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


class DataError(ValueError):
    """A problem with the request or file that is safe to show to the user."""


def today():
    return pd.Timestamp(datetime.now(NPT).date())


@lru_cache(maxsize=128)
def _simulate(symbol):
    dates = pd.date_range(HISTORY_START, HISTORY_END, freq='B')
    n = len(dates)
    base = BASE_PRICES.get(symbol, 500)
    rng = np.random.default_rng(zlib.crc32(symbol.encode()))

    # Random walk in log prices with a per-stock drift and a weak pull to the base price:
    # x[t] = 0.9995 * x[t-1] + r[t], written as an exponential average so it is vectorised.
    drift = rng.choice([-0.0002, -0.0001, 0.0, 0.0001, 0.0002, 0.0003])
    returns = rng.normal(drift, 0.016, n)
    returns[0] = 0
    log_price = pd.Series(returns).ewm(alpha=0.0005, adjust=False).mean().to_numpy() / 0.0005
    close = base * np.exp(log_price)

    open_ = np.concatenate(([base], close[:-1])) * (1 + rng.normal(0, 0.004, n))
    return pd.DataFrame({
        'Open': open_,
        'High': np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.008, n))),
        'Low': np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.008, n))),
        'Close': close,
        'Volume': rng.integers(1000, 100000, n).astype(float),
    }, index=dates)


def simulated_prices(symbol):
    """Simulated daily prices up to today. Later dates are never revealed."""
    return _simulate(symbol).loc[:today()]


def parse_csv(raw):
    """Turn an uploaded CSV into clean daily OHLCV prices, or explain what is wrong."""
    try:
        df = pd.read_csv(io.StringIO(raw.decode('utf-8-sig')), dtype=str, nrows=MAX_ROWS + 1)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError):
        raise DataError('That file could not be read as a CSV.') from None
    if len(df) > MAX_ROWS:
        raise DataError(f'Please keep the file under {MAX_ROWS:,} rows.')

    names = {re.sub(r'[^a-z]', '', str(c).lower()): c for c in df.columns}

    def column(*options):
        return next((df[names[o]] for o in options if o in names), None)

    def numbers(series):
        return pd.to_numeric(series.str.replace(',', '', regex=False).str.strip(), errors='coerce')

    dates = column('date', 'businessdate', 'tradingdate', 'time')
    close = column('close', 'closeprice', 'closingprice', 'ltp', 'lasttradedprice')
    if dates is None or close is None:
        raise DataError('The file needs a "Date" column and a "Close" column.')

    out = pd.DataFrame({'Date': pd.to_datetime(dates, errors='coerce', format='mixed'), 'Close': numbers(close)})
    for target, options in {'Open': ('open', 'openprice'), 'High': ('high', 'highprice', 'max'),
                            'Low': ('low', 'lowprice', 'min'),
                            'Volume': ('volume', 'vol', 'tradedquantity', 'totaltradedquantity', 'qty')}.items():
        found = column(*options)
        out[target] = numbers(found) if found is not None else np.nan
    out = out.replace([np.inf, -np.inf], np.nan).dropna(subset=['Date', 'Close'])
    out['Date'] = pd.to_datetime(out['Date']).dt.normalize()
    out = out[out['Close'] > 0].drop_duplicates('Date', keep='last').set_index('Date').sort_index()
    if len(out) < MIN_ROWS:
        raise DataError(f'Only {len(out)} usable rows were found. At least {MIN_ROWS} daily prices are needed.')

    # Without opening prices, the previous close is the fairest stand-in.
    out['Open'] = out['Open'].where(out['Open'] > 0).fillna(out['Close'].shift()).fillna(out['Close'])
    out['High'] = out[['High', 'Open', 'Close']].max(axis=1)
    out['Low'] = out[['Low', 'Open', 'Close']].min(axis=1)
    out['Volume'] = out['Volume'].fillna(0)
    return out[['Open', 'High', 'Low', 'Close', 'Volume']]


class UploadStore:
    """One user's uploaded price files."""

    def __init__(self, user_dir):
        self.folder = os.path.join(user_dir, 'prices')

    def _path(self, symbol):
        name = symbol.removeprefix(UPLOAD_PREFIX)
        if not re.fullmatch(r'[A-Z0-9]{1,12}', name):
            raise DataError('Use 1 to 12 letters or numbers for the name.')
        return os.path.join(self.folder, name + '.csv')

    def list(self):
        if not os.path.isdir(self.folder):
            return []
        return sorted(UPLOAD_PREFIX + f[:-4] for f in os.listdir(self.folder) if f.endswith('.csv'))

    def save(self, name, raw):
        symbol = UPLOAD_PREFIX + name.strip().upper()
        path = self._path(symbol)
        if symbol not in self.list() and len(self.list()) >= MAX_FILES:
            raise DataError(f'You can keep up to {MAX_FILES} files. Delete one first.')
        prices = parse_csv(raw)
        os.makedirs(self.folder, exist_ok=True)
        prices.to_csv(path)
        return {'symbol': symbol, 'rows': len(prices),
                'start': str(prices.index[0].date()), 'end': str(prices.index[-1].date())}

    def delete(self, symbol):
        path = self._path(symbol)
        if os.path.exists(path):
            os.remove(path)

    def load(self, symbol):
        path = self._path(symbol)
        if not os.path.exists(path):
            raise DataError(f'{symbol} was not found. Uploads are cleared when the server restarts.')
        return pd.read_csv(path, index_col=0, parse_dates=True)
