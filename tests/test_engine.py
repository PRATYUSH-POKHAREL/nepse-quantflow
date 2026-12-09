import numpy as np
import pandas as pd
import pytest

from quantflow import engine, optimize, strategies
from quantflow.costs import trade_cost
from quantflow.data import DataError, simulated_prices


def whole(df):
    return np.ones(len(df), dtype=bool)


def test_signal_fills_at_next_open(make_prices):
    df = make_prices([100, 100, 110, 120, 130], [100, 105, 115, 125, 135])
    result = engine.backtest(df, np.array([0, 1, 0, -1, 0]), whole(df), 100_000)
    assert [(o['date'], o['price']) for o in result['orders']] == [('2024-01-03', 110.0), ('2024-01-05', 130.0)]


def test_cash_adds_up_after_fees_and_tax(make_prices):
    df = make_prices([100, 100, 150, 150])
    result = engine.backtest(df, np.array([1, -1, 0, 0]), whole(df), 100_000)
    buy, sell = result['orders']
    shares = buy['shares']
    paid = shares * 100 + trade_cost(shares * 100)
    received = shares * 150 - trade_cost(shares * 150)
    tax = (received - paid) * 0.05
    assert result['final_equity'] == pytest.approx(100_000 - paid + received - tax, abs=0.02)
    assert sell['profit'] == pytest.approx(received - paid - tax, abs=0.01)
    assert result['win_rate'] == 100


def test_last_day_signal_cannot_trade(make_prices):
    df = make_prices([100, 101, 102])
    assert engine.backtest(df, np.array([0, 0, 1]), whole(df), 100_000)['orders'] == []


@pytest.mark.parametrize('name', strategies.STRATEGIES)
def test_no_look_ahead(name):
    """Changing future prices must not change any earlier signal."""
    df = simulated_prices('NABIL').iloc[:600]
    altered = df.copy()
    altered.iloc[400:] *= 3
    params = strategies.clean_params(name)
    before, after = strategies.signals(name, df, params), strategies.signals(name, altered, params)
    assert (before[:400] == after[:400]).all()


def test_drawdown_counts_losses_from_the_starting_cash():
    equity = pd.Series([90.0, 95.0, 80.0])
    assert engine.drawdown(equity, 100).min() == pytest.approx(-20)


def test_sharpe_matches_definition():
    returns = np.array([0.01, -0.005, 0.02, 0.0])
    assert engine.sharpe(returns) == pytest.approx(returns.mean() / returns.std(ddof=1) * np.sqrt(252))
    assert engine.sharpe(np.zeros(10)) == 0


def test_rsi_extremes_and_flat_prices():
    rising, flat = pd.Series(np.arange(1.0, 40)), pd.Series(np.full(40, 5.0))
    assert strategies.rsi(rising, 14).iloc[-1] == pytest.approx(100)
    assert strategies.rsi(flat, 14).iloc[-1] == pytest.approx(50)


def test_custom_breakout_rule(make_prices):
    df = make_prices([10, 10, 10, 10, 15, 15, 5, 5])
    spec = {'entry': [{'left': {'kind': 'close'}, 'op': '>', 'right': {'kind': 'highest', 'period': 3}}],
            'exit': [{'left': {'kind': 'close'}, 'op': '<', 'right': {'kind': 'lowest', 'period': 3}}]}
    signals = strategies.custom_signals(df, spec)
    assert signals[4] == 1 and signals[6] == -1 and not signals[:4].any()


@pytest.mark.parametrize('params', [{'fast_ma': 50, 'slow_ma': 20}, {'fast_ma': 'abc'}, {'fast_ma': 0}, {'fast_ma': 'nan'}])
def test_bad_settings_are_rejected(params):
    with pytest.raises(DataError):
        strategies.clean_params('ma_crossover', params)


def test_optimiser_ranks_on_training_data_only():
    df = simulated_prices('NTC')
    changed = df.copy()
    result = optimize.optimise(df, '2020-01-01', '2023-12-31', 100_000, 'bollinger')
    changed.loc[result['split']:] *= np.linspace(1, 2, len(changed.loc[result['split']:]))[:, None]
    again = optimize.optimise(changed, '2020-01-01', '2023-12-31', 100_000, 'bollinger')
    assert [r['label'] for r in result['rows']] == [r['label'] for r in again['rows']]
    assert [r['train'] for r in result['rows']] == [r['train'] for r in again['rows']]


def test_walk_forward_tests_only_after_tuning():
    result = optimize.walk_forward(simulated_prices('NTC'), '2020-01-01', '2023-12-31', 100_000, 'ma_crossover')
    assert len(result['windows']) == 6
    for w in result['windows']:
        assert w['train'][-10:] < w['test'][:10]
    assert result['dates'] == sorted(set(result['dates']))
    assert len(result['dates']) == len(result['equity']) == len(result['hold'])
