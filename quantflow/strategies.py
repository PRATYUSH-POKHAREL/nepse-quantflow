"""Trading rules.

Each strategy turns a price table into an array of signals, one per day:
1 = buy, -1 = sell, 0 = do nothing. A signal only uses prices up to and including
that day's close. The engine acts on it at the next day's open.
"""

from itertools import product

import numpy as np

from .data import DataError

# ---------- indicators ----------

def sma(series, period):
    return series.rolling(period).mean()


def rsi(close, period):
    """Relative Strength Index with Wilder's smoothing."""
    change = close.diff()
    gain = change.clip(lower=0).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    loss = (-change.clip(upper=0)).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    total = gain + loss
    return (100 * gain / total.where(total > 0)).where(total.isna() | (total > 0), 50.0)


def bollinger(close, period, width):
    middle, spread = sma(close, period), close.rolling(period).std(ddof=0)
    return middle - width * spread, middle + width * spread


def crosses_above(a, b):
    return (a > b) & (a.shift() <= b.shift())


def _signals(buy, sell):
    return np.where(buy, 1, np.where(sell, -1, 0))


# ---------- built-in strategies ----------

def ma_crossover(df, fast_ma=20, slow_ma=50):
    fast, slow = sma(df['Close'], fast_ma), sma(df['Close'], slow_ma)
    return _signals(crosses_above(fast, slow), crosses_above(slow, fast))


def rsi_reversal(df, rsi_period=14, rsi_oversold=35, rsi_overbought=65):
    value = rsi(df['Close'], rsi_period)
    return _signals(crosses_above(value, value * 0 + rsi_oversold), crosses_above(value * 0 + rsi_overbought, value))


def bollinger_reversion(df, bb_period=20, bb_std=2.0):
    lower, upper = bollinger(df['Close'], bb_period, bb_std)
    return _signals(df['Close'] <= lower, df['Close'] >= upper)


def buy_hold(df):
    return np.ones(len(df), dtype=int)


# name -> (function, label, parameters as (default, low, high), grid for the optimiser)
STRATEGIES = {
    'ma_crossover': (ma_crossover, 'MA {fast_ma}/{slow_ma}',
                     {'fast_ma': (20, 2, 200), 'slow_ma': (50, 3, 400)},
                     {'fast_ma': [5, 10, 15, 20, 30, 40], 'slow_ma': [20, 30, 50, 75, 100, 150, 200]}),
    'rsi': (rsi_reversal, 'RSI {rsi_period}, {rsi_oversold}/{rsi_overbought}',
            {'rsi_period': (14, 2, 100), 'rsi_oversold': (35, 1, 99), 'rsi_overbought': (65, 1, 99)},
            {'rsi_period': [7, 10, 14, 21], 'rsi_oversold': [25, 30, 35, 40], 'rsi_overbought': [60, 65, 70, 75]}),
    'bollinger': (bollinger_reversion, 'Bollinger {bb_period}, {bb_std:g} SD',
                  {'bb_period': (20, 2, 200), 'bb_std': (2.0, 0.5, 5.0)},
                  {'bb_period': [10, 15, 20, 25, 30], 'bb_std': [1.5, 2.0, 2.5, 3.0]}),
    'buy_hold': (buy_hold, 'Buy and hold', {}, {}),
}


def clean_params(strategy, raw=None):
    """Fill in defaults and reject settings that make no sense."""
    if strategy not in STRATEGIES:
        raise DataError('Unknown strategy.')
    params = {}
    for name, (default, low, high) in STRATEGIES[strategy][2].items():
        value = (raw or {}).get(name)
        try:
            value = type(default)(default if value in (None, '') else float(value))
        except (TypeError, ValueError, OverflowError):
            raise DataError(f'{name} must be a number.') from None
        if not low <= value <= high:
            raise DataError(f'{name} must be between {low} and {high}.')
        params[name] = value
    if strategy == 'ma_crossover' and params['fast_ma'] >= params['slow_ma']:
        raise DataError('The fast average must be shorter than the slow one.')
    if strategy == 'rsi' and params['rsi_oversold'] >= params['rsi_overbought']:
        raise DataError('The oversold level must be below the overbought level.')
    return params


def label(strategy, params):
    return STRATEGIES[strategy][1].format(**params)


def signals(strategy, df, params):
    return STRATEGIES[strategy][0](df, **params)


def grid(strategy):
    """Every sensible combination of settings for the optimiser."""
    options = STRATEGIES[strategy][3]
    if not options:
        raise DataError('Buy and hold has no settings to optimise.')
    combos = (dict(zip(options, values)) for values in product(*options.values()))
    return [c for c in combos if strategy != 'ma_crossover' or c['fast_ma'] < c['slow_ma']]


# ---------- no-code strategies ----------

INDICATORS = {
    'close': lambda df, n: df['Close'],
    'sma': lambda df, n: sma(df['Close'], n),
    'rsi': lambda df, n: rsi(df['Close'], n),
    'bb_lower': lambda df, n: bollinger(df['Close'], n, 2)[0],
    'bb_upper': lambda df, n: bollinger(df['Close'], n, 2)[1],
    'highest': lambda df, n: df['High'].shift().rolling(n).max(),
    'lowest': lambda df, n: df['Low'].shift().rolling(n).min(),
    'volume': lambda df, n: df['Volume'],
    'avg_volume': lambda df, n: sma(df['Volume'], n),
}
OPERATORS = {
    '>': lambda a, b: a > b,
    '<': lambda a, b: a < b,
    'crosses_above': crosses_above,
    'crosses_below': lambda a, b: crosses_above(b, a),
}


def custom_signals(df, spec):
    """Signals from rules built in the browser: {entry: [...], exit: [...], entry_logic, exit_logic}."""
    def operand(side):
        kind = side.get('kind')
        try:
            if kind == 'number':
                return df['Close'] * 0 + float(side.get('value'))
            period = int(side.get('period') or 14)
        except (TypeError, ValueError, OverflowError):
            raise DataError('Every rule needs valid numbers.') from None
        if kind not in INDICATORS:
            raise DataError('Unknown indicator in a rule.')
        if not 2 <= period <= 400:
            raise DataError('Periods must be between 2 and 400 days.')
        return INDICATORS[kind](df, period)

    def rules(name):
        items = spec.get(name) or []
        if not 1 <= len(items) <= 6:
            raise DataError('Add between 1 and 6 rules for both buying and selling.')
        checks = []
        for rule in items:
            if rule.get('op') not in OPERATORS:
                raise DataError('Unknown comparison in a rule.')
            checks.append(OPERATORS[rule['op']](operand(rule.get('left') or {}), operand(rule.get('right') or {})))
        combine = np.logical_or if spec.get(name + '_logic') == 'OR' else np.logical_and
        return combine.reduce([c.to_numpy() for c in checks])

    return _signals(rules('entry'), rules('exit'))
