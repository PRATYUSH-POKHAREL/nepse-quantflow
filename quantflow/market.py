"""Market overview worked out from the same simulated prices the backtests use."""

from collections import defaultdict
from datetime import datetime
from functools import lru_cache

import numpy as np

from .data import NPT, simulated_prices, today
from .stocks import get_all_stocks


def is_open(now=None):
    """NEPSE trades Monday to Friday, 11:00 to 15:00 Nepal time (public holidays not included)."""
    now = now or datetime.now(NPT)
    return now.weekday() < 5 and 11 <= now.hour < 15


def overview():
    return {**_daily_overview(today()), 'market_open': is_open()}


@lru_cache(maxsize=2)
def _daily_overview(day):
    stocks, sectors, growth, turnover = [], defaultdict(list), [], 0.0
    for stock in get_all_stocks():
        prices = simulated_prices(stock['symbol'])
        close = prices['Close'].to_numpy()[-260:]
        change = (close[-1] / close[-2] - 1) * 100
        stocks.append({'symbol': stock['symbol'], 'name': stock['name'], 'sector': stock['sector'],
                       'price': round(float(close[-1]), 2), 'change_pct': round(float(change), 2)})
        sectors[stock['sector']].append(change)
        growth.append(close / close[0])
        turnover += close[-1] * prices['Volume'].iloc[-1]
    # An equal-weighted index: 1,000 a year ago, moved by the average stock.
    index = np.mean(growth, axis=0) * 1000
    stocks.sort(key=lambda s: s['change_pct'], reverse=True)
    return {
        'date': str(prices.index[-1].date()),
        'index': round(float(index[-1]), 2),
        'index_change': round(float(index[-1] - index[-2]), 2),
        'index_change_pct': round(float(index[-1] / index[-2] - 1) * 100, 2),
        'history': {'dates': [str(d.date()) for d in prices.index[-260:]],
                    'values': [round(float(v), 2) for v in index]},
        'turnover': round(turnover),
        'advances': sum(s['change_pct'] > 0 for s in stocks),
        'declines': sum(s['change_pct'] < 0 for s in stocks),
        'unchanged': sum(s['change_pct'] == 0 for s in stocks),
        'stocks': stocks,
        'sectors': sorted(({'sector': k, 'change_pct': round(float(np.mean(v)), 2)} for k, v in sectors.items()),
                          key=lambda s: s['change_pct'], reverse=True),
    }
