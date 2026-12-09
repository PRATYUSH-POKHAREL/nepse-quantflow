"""Parameter search, with checks that show whether the winner was skill or luck."""

import numpy as np
import pandas as pd

from . import strategies
from .data import DataError
from .engine import backtest, chart_dates, check_capital, hold_curve, simulate, window


def _run_grid(df, mask, capital, strategy, all_signals):
    results = []
    for params, signals in all_signals:
        result = backtest(df, signals, mask, capital, strategies.label(strategy, params), detail=False)
        results.append({**result, 'params': params})
    return results


def _best(results):
    # Settings that never traded score 0, so prefer ones that did.
    return max(results, key=lambda r: (r['closed_trades'] > 0, r['sharpe_ratio']))


def _grid_signals(df, strategy):
    return [(p, strategies.signals(strategy, df, p)) for p in strategies.grid(strategy)]


def optimise(df, start, end, capital, strategy, train_share=0.7):
    """Rank every setting on the first 70% of the dates, then score it on the unseen 30%."""
    capital, mask = check_capital(capital), window(df, start, end)
    days = df.index[mask]
    split = days[int(len(days) * train_share)]
    if len(days) < 120:
        raise DataError('Choose a longer date range. The optimiser needs at least 120 trading days.')
    all_signals = _grid_signals(df, strategy)
    train = _run_grid(df, mask & (df.index < split), capital, strategy, all_signals)
    test = _run_grid(df, mask & (df.index >= split), capital, strategy, all_signals)
    rows = [{'label': a['strategy'], 'params': a['params'], 'train': a, 'test': b} for a, b in zip(train, test)]
    rows.sort(key=lambda r: (r['train']['closed_trades'] > 0, r['train']['sharpe_ratio']), reverse=True)
    by_test = sorted(rows, key=lambda r: r['test']['sharpe_ratio'], reverse=True)
    hold = backtest(df, strategies.buy_hold(df), mask & (df.index >= split), capital, detail=False)
    return {'rows': rows, 'tested': len(rows), 'split': str(split.date()),
            'winner_test_rank': by_test.index(rows[0]) + 1, 'hold_test_return': hold['total_return']}


def walk_forward(df, start, end, capital, strategy, train_months=12, test_months=6):
    """Repeatedly tune on one year, then trade the next six months with those settings.

    Only the six-month periods count towards the result. They are joined end to end,
    each marked at its closing value.
    """
    capital, mask = check_capital(capital), window(df, start, end)
    days = df.index[mask]
    last = days[-1]
    all_signals = _grid_signals(df, strategy)
    train_start, value, curves, windows = days[0], capital, [], []

    while True:
        test_start = train_start + pd.DateOffset(months=train_months)
        test_end = min(test_start + pd.DateOffset(months=test_months) - pd.Timedelta(days=1), last)
        train = (df.index >= train_start) & (df.index < test_start)
        test = (df.index >= test_start) & (df.index <= test_end)
        if train.sum() < 60 or test.sum() < 20:
            break
        best = _best(_run_grid(df, train, capital, strategy, all_signals))
        signals = next(s for p, s in all_signals if p == best['params'])
        outcome = backtest(df, signals, test, value, detail=False)
        fills = np.concatenate(([0], signals[:-1]))[test]
        curves.append(simulate(df[test], fills, value)[0])
        value = float(curves[-1].iloc[-1])
        windows.append({
            'train': f'{train_start.date()} to {(test_start - pd.Timedelta(days=1)).date()}',
            'test': f'{test_start.date()} to {test_end.date()}',
            'chosen': best['strategy'], 'train_sharpe': best['sharpe_ratio'],
            'test_sharpe': outcome['sharpe_ratio'], 'test_return': outcome['total_return'],
        })
        train_start += pd.DateOffset(months=test_months)

    if not windows:
        raise DataError('Choose a range of at least 14 months, so there is a year to tune on and time left to test.')
    curve = pd.concat(curves)
    hold = hold_curve(df, df.index.isin(curve.index), capital)
    shown = chart_dates(curve.index)
    return {
        'windows': windows, 'dates': [str(d.date()) for d in shown],
        'equity': curve.loc[shown].round(2).tolist(), 'hold': hold.loc[shown].round(2).tolist(),
        'total_return': round((value / capital - 1) * 100, 2),
        'hold_return': round(float(hold.iloc[-1] / capital - 1) * 100, 2),
        'profitable': sum(w['test_return'] > 0 for w in windows),
        'avg_train_sharpe': round(sum(w['train_sharpe'] for w in windows) / len(windows), 2),
        'avg_test_sharpe': round(sum(w['test_sharpe'] for w in windows) / len(windows), 2),
    }
